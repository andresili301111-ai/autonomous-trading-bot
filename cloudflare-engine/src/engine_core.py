"""Cloudflare-compatible, deterministic Demo strategy and risk evaluation.

This module deliberately has no exchange I/O, native extensions, threads, or
persistent in-memory state. The TypeScript execution gateway owns venue calls;
this Python module only evaluates market snapshots and emits bounded proposals.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation, ROUND_DOWN, ROUND_UP
from typing import Any

ZERO = Decimal("0")
ONE = Decimal("1")
FAST_PERIOD = 5
SLOW_PERIOD = 20

# Operator-owned limits. User configuration may lower these values, never raise them.
MAX_ORDER_NOTIONAL = Decimal(25)
MAX_POSITION_NOTIONAL = Decimal(100)
MAX_TOTAL_EXPOSURE = Decimal(250)
MAX_DAILY_LOSS = Decimal("0.03")
MAX_DRAWDOWN = Decimal("0.10")
MAX_ORDER_EQUITY_FRACTION = Decimal("0.20")
STOP_LOSS_FRACTION = Decimal("0.02")
TAKE_PROFIT_FRACTION = Decimal("0.04")
MAX_MARKET_AGE_MS = 10_000
MAX_ACCOUNT_AGE_MS = 5_000


def _decimal(value: object, field: str, *, positive: bool = False) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"{field} is missing or invalid")
    try:
        result = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as error:
        raise ValueError(f"{field} is not a valid decimal") from error
    if not result.is_finite() or (positive and result <= ZERO):
        raise ValueError(f"{field} must be finite" + (" and positive" if positive else ""))
    return result


def _integer(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field} must be an integer")
    return value


def _floor_step(value: Decimal, step: Decimal) -> Decimal:
    if step <= ZERO:
        raise ValueError("quantity step must be positive")
    return (value / step).to_integral_value(rounding=ROUND_DOWN) * step


def _ceil_step(value: Decimal, step: Decimal) -> Decimal:
    if step <= ZERO:
        raise ValueError("price tick must be positive")
    return (value / step).to_integral_value(rounding=ROUND_UP) * step


def _result(signal: str | None, reason: str, **extra: Any) -> dict[str, Any]:
    return {"engine": "python-cloudflare-v1", "strategy": "sma-cross-5-20", "signal": signal,
            "allowed": False, "reason": reason, **extra}


def evaluate(payload: Mapping[str, Any], *, now_ms: int | None = None) -> dict[str, Any]:
    """Evaluate one closed-candle snapshot; never sends or simulates an order."""
    if not isinstance(payload, Mapping):
        raise TypeError("payload must be an object")
    if payload.get("account_mode") != "demo":
        return _result(None, "only Bybit Demo account mode is accepted")
    if payload.get("market_type") != "spot":
        return _result(None, "initial Cloudflare engine release supports Spot only")
    symbol = payload.get("symbol")
    if not isinstance(symbol, str) or not symbol.isalnum() or not symbol.isupper():
        return _result(None, "symbol is invalid")

    market = payload.get("market")
    account = payload.get("account")
    bars = payload.get("bars")
    if not isinstance(market, Mapping) or not isinstance(account, Mapping):
        return _result(None, "market metadata and account snapshot are required")
    if market.get("active") is not True:
        return _result(None, "market is inactive or its active status is unknown")
    if not isinstance(bars, Sequence) or isinstance(bars, (str, bytes)):
        return _result(None, "closed OHLCV bars are required")
    if len(bars) < SLOW_PERIOD + 1 or len(bars) > 200:
        return _result(None, "insufficient or excessive closed candle history")

    current_time = now_ms if now_ms is not None else __import__("time").time_ns() // 1_000_000
    market_timestamp = _integer(payload.get("market_data_timestamp_ms"), "market_data_timestamp_ms")
    account_timestamp = _integer(account.get("updated_at_ms"), "account.updated_at_ms")
    if market_timestamp > current_time + 1_000 or current_time - market_timestamp > MAX_MARKET_AGE_MS:
        return _result(None, "market data is stale or timestamp is in the future")
    if account_timestamp > current_time + 1_000 or current_time - account_timestamp > MAX_ACCOUNT_AGE_MS:
        return _result(None, "account snapshot is stale or timestamp is in the future")

    closes: list[Decimal] = []
    previous_timestamp = -1
    for index, bar in enumerate(bars):
        if not isinstance(bar, Mapping):
            return _result(None, "bar record is invalid")
        timestamp = _integer(bar.get("timestamp_ms"), f"bars[{index}].timestamp_ms")
        if timestamp <= previous_timestamp or timestamp > current_time:
            return _result(None, "bar timestamps are not strictly increasing and closed")
        previous_timestamp = timestamp
        closes.append(_decimal(bar.get("close"), f"bars[{index}].close", positive=True))

    previous = closes[:-1]
    current_fast = sum(closes[-FAST_PERIOD:], ZERO) / FAST_PERIOD
    current_slow = sum(closes[-SLOW_PERIOD:], ZERO) / SLOW_PERIOD
    previous_fast = sum(previous[-FAST_PERIOD:], ZERO) / FAST_PERIOD
    previous_slow = sum(previous[-SLOW_PERIOD:], ZERO) / SLOW_PERIOD
    crossed_up = previous_fast <= previous_slow and current_fast > current_slow
    crossed_down = previous_fast >= previous_slow and current_fast < current_slow

    if not crossed_up and not crossed_down:
        return _result(None, "no moving-average crossover", fast_sma=str(current_fast),
                       slow_sma=str(current_slow))

    mark = _decimal(account.get("mark_price"), "account.mark_price", positive=True)
    equity = _decimal(account.get("equity"), "account.equity", positive=True)
    available = _decimal(account.get("available_balance"), "account.available_balance")
    position_qty = _decimal(account.get("position_qty", "0"), "account.position_qty")
    daily_start = _decimal(account.get("daily_start_equity"), "account.daily_start_equity", positive=True)
    peak_equity = _decimal(account.get("peak_equity"), "account.peak_equity", positive=True)
    gross_exposure = _decimal(account.get("gross_exposure", "0"), "account.gross_exposure")
    open_positions = _integer(account.get("open_positions", 0), "account.open_positions")
    if min(available, position_qty, gross_exposure) < ZERO:
        return _result(None, "account contains negative balances or exposure")
    if peak_equity < equity:
        return _result(None, "peak equity snapshot is inconsistent")

    daily_loss = max(ZERO, (daily_start - equity) / daily_start)
    drawdown = max(ZERO, (peak_equity - equity) / peak_equity)
    if daily_loss >= MAX_DAILY_LOSS:
        return _result(None, "daily loss limit reached", daily_loss=str(daily_loss))
    if drawdown >= MAX_DRAWDOWN:
        return _result(None, "maximum drawdown reached", drawdown=str(drawdown))

    config = payload.get("config") or {}
    if not isinstance(config, Mapping):
        return _result(None, "strategy configuration is invalid")
    requested_notional = _decimal(config.get("order_notional_usdt", "10"),
                                  "config.order_notional_usdt", positive=True)
    order_cap = min(requested_notional, MAX_ORDER_NOTIONAL,
                    equity * MAX_ORDER_EQUITY_FRACTION)
    if crossed_up:
        order_cap = min(order_cap, available)
    position_notional = position_qty * mark
    if crossed_up:
        if position_qty > ZERO or open_positions > 0:
            return _result(None, "entry blocked: an existing Spot position is present")
        remaining_position_cap = MAX_POSITION_NOTIONAL - position_notional
        remaining_total_cap = MAX_TOTAL_EXPOSURE - gross_exposure
        order_notional = min(order_cap, remaining_position_cap, remaining_total_cap)
        if order_notional <= ZERO:
            return _result(None, "position or portfolio exposure limit reached")
        step = _decimal(market.get("qty_step"), "market.qty_step", positive=True)
        quantity = _floor_step(order_notional / mark, step)
        min_qty = _decimal(market.get("min_qty"), "market.min_qty", positive=True)
        min_notional = _decimal(market.get("min_notional", "0"), "market.min_notional")
        if quantity < min_qty or quantity * mark < min_notional:
            return _result(None, "approved size is below the exchange minimum")
        tick_size = _decimal(market.get("tick_size"), "market.tick_size", positive=True)
        stop_loss = _floor_step(mark * (ONE - STOP_LOSS_FRACTION), tick_size)
        take_profit = _ceil_step(mark * (ONE + TAKE_PROFIT_FRACTION), tick_size)
        if stop_loss <= ZERO or stop_loss >= mark or take_profit <= mark:
            return _result(None, "protective TP/SL prices failed validation")
        return {"engine": "python-cloudflare-v1", "strategy": "sma-cross-5-20",
                "symbol": symbol, "signal": "buy", "allowed": True,
                "reason": "bullish SMA crossover; Spot risk limits passed",
                "quantity": format(quantity, "f"), "quote_notional": format(quantity * mark, "f"),
                "market_unit": "baseCoin", "stop_loss_price": format(stop_loss, "f"),
                "take_profit_price": format(take_profit, "f"),
                "reference_price": format(mark, "f"), "fast_sma": str(current_fast),
                "slow_sma": str(current_slow), "risk_policy": "spot-demo-v1"}

    if position_qty <= ZERO:
        return _result(None, "exit blocked: no Spot inventory is available")
    if open_positions < 1:
        return _result(None, "exit blocked: account position count is inconsistent")
    remaining_total_cap = MAX_TOTAL_EXPOSURE
    order_notional = min(order_cap, position_qty * mark, remaining_total_cap)
    step = _decimal(market.get("qty_step"), "market.qty_step", positive=True)
    quantity = min(position_qty, _floor_step(order_notional / mark, step))
    min_qty = _decimal(market.get("min_qty"), "market.min_qty", positive=True)
    min_notional = _decimal(market.get("min_notional", "0"), "market.min_notional")
    if quantity < min_qty or quantity * mark < min_notional:
        return _result(None, "exit size is below the exchange minimum")
    return {"engine": "python-cloudflare-v1", "strategy": "sma-cross-5-20",
            "symbol": symbol, "signal": "sell", "allowed": True,
            "reason": "bearish SMA crossover; Spot inventory reduction only",
            "quantity": format(quantity, "f"), "quote_notional": format(quantity * mark, "f"),
            "market_unit": "baseCoin", "stop_loss_price": None,
            "reference_price": format(mark, "f"), "fast_sma": str(current_fast),
            "slow_sma": str(current_slow), "risk_policy": "spot-demo-v1"}
