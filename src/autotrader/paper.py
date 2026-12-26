"""Persistent-state-friendly paper trading state transitions.

The module is deterministic and venue-neutral. It simulates fills only; it has
no broker adapter, API keys, or live-order path.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re
from typing import Any

from autotrader.contracts import Bar, OrderIntent, Side
from autotrader.risk import RiskLimits, RiskManager, RiskSnapshot

D = Decimal
ZERO = D("0")
ONE = D("1")
_ALLOWED_INTERVALS = frozenset({"1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d", "3d", "1w", "1M"})


def _decimal(value: Any, name: str) -> Decimal:
    try:
        result = D(str(value))
    except (InvalidOperation, ValueError, TypeError) as error:
        raise ValueError(f"{name} must be a valid decimal number") from error
    if not result.is_finite():
        raise ValueError(f"{name} must be finite")
    return result


def validate_paper_config(config: dict[str, Any]) -> dict[str, Any]:
    required = (
        "symbol", "interval", "strategy", "fast_period", "slow_period", "quantity",
        "initial_cash", "fee_rate", "slippage_rate", "max_order_notional",
        "max_position_notional", "max_daily_loss_fraction",
        "max_drawdown_fraction", "max_open_positions",
    )
    missing = [key for key in required if key not in config]
    if missing:
        raise ValueError(f"missing required paper configuration: {', '.join(missing)}")
    if not isinstance(config["symbol"], str) or not re.fullmatch(r"[A-Z0-9]{5,20}", config["symbol"]):
        raise ValueError("symbol must be an uppercase alphanumeric spot symbol")
    if config["interval"] not in _ALLOWED_INTERVALS:
        raise ValueError("unsupported Binance kline interval")
    if config["strategy"] != "sma_cross":
        raise ValueError("strategy must be explicitly set to the supported value: sma_cross")
    fast = int(config["fast_period"])
    slow = int(config["slow_period"])
    if fast < 1 or slow < 2 or fast >= slow or slow > 990:
        raise ValueError("periods must satisfy 1 <= fast_period < slow_period <= 990")
    if _decimal(config["quantity"], "quantity") <= ZERO:
        raise ValueError("quantity must be positive")
    if _decimal(config["initial_cash"], "initial_cash") <= ZERO:
        raise ValueError("initial_cash must be positive")
    for key in ("fee_rate", "slippage_rate"):
        value = _decimal(config[key], key)
        if not ZERO <= value < ONE:
            raise ValueError(f"{key} must be in [0, 1)")
    RiskLimits(
        max_order_notional=_decimal(config["max_order_notional"], "max_order_notional"),
        max_position_notional=_decimal(config["max_position_notional"], "max_position_notional"),
        max_daily_loss_fraction=_decimal(config["max_daily_loss_fraction"], "max_daily_loss_fraction"),
        max_drawdown_fraction=_decimal(config["max_drawdown_fraction"], "max_drawdown_fraction"),
        max_open_positions=int(config["max_open_positions"]),
    )
    return {
        **config,
        "fast_period": fast,
        "slow_period": slow,
        "max_open_positions": int(config["max_open_positions"]),
    }


def initial_paper_state(config: dict[str, Any]) -> dict[str, Any]:
    cash = str(D(str(config["initial_cash"])))
    return {
        "cash": cash,
        "position_quantity": "0",
        "average_entry_price": "0",
        "day_start_equity": cash,
        "peak_equity": cash,
        "last_bar_timestamp": None,
        "day": None,
        "closes": [],
        "previous_fast": None,
        "previous_slow": None,
        "pending_order": None,
        "last_equity": cash,
        "realized_pnl": "0",
        "last_event": None,
        "trading_enabled": False,
    }


def warmup_paper_state(config: dict[str, Any], bars: list[Bar] | tuple[Bar, ...]) -> dict[str, Any]:
    """Seed indicators from history without simulating trades before session start."""
    config = validate_paper_config(config)
    if not bars:
        raise ValueError("at least one closed candle is required to start paper trading")
    previous_timestamp = None
    for bar in bars:
        if bar.symbol != config["symbol"]:
            raise ValueError("warmup candle symbol does not match paper session")
        if previous_timestamp is not None and bar.timestamp <= previous_timestamp:
            raise ValueError("warmup candles must be strictly chronological")
        previous_timestamp = bar.timestamp

    state = initial_paper_state(config)
    closes = [bar.close for bar in bars[-config["slow_period"]:]]
    state["closes"] = [str(value) for value in closes]
    if len(closes) >= config["slow_period"]:
        fast = sum(closes[-config["fast_period"]:], ZERO) / D(config["fast_period"])
        slow = sum(closes, ZERO) / D(config["slow_period"])
        state["previous_fast"] = str(fast)
        state["previous_slow"] = str(slow)
    state["last_bar_timestamp"] = bars[-1].timestamp.isoformat()
    state["day"] = bars[-1].timestamp.date().isoformat()
    state["day_start_equity"] = str(D(config["initial_cash"]))
    return state


def process_paper_bar(
    state: dict[str, Any],
    bar: Bar,
    config: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Apply one new closed bar, filling prior signals at this bar's open."""
    config = validate_paper_config(config)
    if bar.symbol != config["symbol"]:
        raise ValueError("bar symbol does not match paper session")
    last_timestamp = state.get("last_bar_timestamp")
    if last_timestamp and bar.timestamp.isoformat() <= last_timestamp:
        return state, []

    cash = D(state["cash"])
    position = D(state["position_quantity"])
    average_entry = D(state["average_entry_price"])
    realized = D(state["realized_pnl"])
    fee_rate = D(str(config["fee_rate"]))
    slippage = D(str(config["slippage_rate"]))
    quantity = D(str(config["quantity"]))
    events: list[dict[str, str]] = []

    # Reset the daily baseline before evaluating an order at the new UTC day.
    current_day = bar.timestamp.date().isoformat()
    if state.get("day") != current_day:
        state["day"] = current_day
        state["day_start_equity"] = str(cash + position * bar.open)

    # Fill an order generated on the previous closed candle at this candle's open.
    pending = state.get("pending_order")
    if pending:
        side = Side(pending["side"])
        fill_price = bar.open * (ONE + slippage if side is Side.BUY else ONE - slippage)
        equity_at_open = cash + position * fill_price
        day_start = D(state["day_start_equity"])
        peak = max(D(state["peak_equity"]), equity_at_open)
        limits = RiskLimits(
            max_order_notional=D(str(config["max_order_notional"])),
            max_position_notional=D(str(config["max_position_notional"])),
            max_daily_loss_fraction=D(str(config["max_daily_loss_fraction"])),
            max_drawdown_fraction=D(str(config["max_drawdown_fraction"])),
            max_open_positions=int(config["max_open_positions"]),
        )
        intent = OrderIntent(config["symbol"], side, D(pending["quantity"]), pending["reason"])
        snapshot = RiskSnapshot(
            equity=equity_at_open,
            day_start_equity=day_start,
            peak_equity=peak,
            current_position_quantity=position,
            mark_price=fill_price,
            open_positions_count=1 if position > ZERO else 0,
            contract_multiplier=ONE,
        )
        decision = RiskManager(limits).evaluate(intent, snapshot)
        fee = fill_price * intent.quantity * fee_rate
        if not decision.allowed:
            events.append({"type": "rejected", "reason": decision.reason, "side": side.value})
        elif side is Side.BUY:
            total_cost = fill_price * intent.quantity + fee
            if total_cost > cash:
                events.append({"type": "rejected", "reason": "insufficient paper cash", "side": side.value})
            else:
                new_position = position + intent.quantity
                average_entry = (
                    (average_entry * position + fill_price * intent.quantity) / new_position
                    if new_position > ZERO else ZERO
                )
                cash -= total_cost
                position = new_position
                events.append({
                    "type": "fill", "side": side.value, "quantity": str(intent.quantity),
                    "price": str(fill_price), "fee": str(fee), "reason": intent.reason,
                })
        else:
            if intent.quantity > position:
                events.append({"type": "rejected", "reason": "sell exceeds paper position", "side": side.value})
            else:
                proceeds = fill_price * intent.quantity - fee
                cash += proceeds
                realized += (fill_price - average_entry) * intent.quantity - fee
                position -= intent.quantity
                if position == ZERO:
                    average_entry = ZERO
                events.append({
                    "type": "fill", "side": side.value, "quantity": str(intent.quantity),
                    "price": str(fill_price), "fee": str(fee), "reason": intent.reason,
                })
        state["pending_order"] = None

    closes = [D(value) for value in state.get("closes", [])]
    closes.append(bar.close)
    closes = closes[-config["slow_period"]:]
    fast = slow = None
    if len(closes) >= config["slow_period"]:
        fast = sum(closes[-config["fast_period"]:], ZERO) / D(config["fast_period"])
        slow = sum(closes, ZERO) / D(config["slow_period"])
        previous_fast = D(state["previous_fast"]) if state.get("previous_fast") is not None else None
        previous_slow = D(state["previous_slow"]) if state.get("previous_slow") is not None else None
        if previous_fast is not None and previous_slow is not None:
            crossed_up = previous_fast <= previous_slow and fast > slow
            crossed_down = previous_fast >= previous_slow and fast < slow
            if crossed_up and position == ZERO:
                state["pending_order"] = {
                    "side": Side.BUY.value, "quantity": str(quantity),
                    "reason": "SMA bullish crossover",
                }
            elif crossed_down and position > ZERO:
                state["pending_order"] = {
                    "side": Side.SELL.value, "quantity": str(min(quantity, position)),
                    "reason": "SMA bearish crossover",
                }
        state["previous_fast"] = str(fast)
        state["previous_slow"] = str(slow)

    equity = cash + position * bar.close
    peak_equity = max(D(state["peak_equity"]), equity)
    state.update({
        "cash": str(cash),
        "position_quantity": str(position),
        "average_entry_price": str(average_entry),
        "peak_equity": str(peak_equity),
        "last_equity": str(equity),
        "realized_pnl": str(realized),
        "closes": [str(value) for value in closes],
        "last_bar_timestamp": bar.timestamp.isoformat(),
        "last_event": events[-1] if events else None,
    })
    return state, events
