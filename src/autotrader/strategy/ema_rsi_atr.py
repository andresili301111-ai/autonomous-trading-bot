"""Deterministic EMA/RSI/ATR Spot strategy for Bybit Demo."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from autotrader.contracts import Side
from autotrader.engine.signals import SignalProposal

ZERO = Decimal(0)
ONE = Decimal(1)


def _d(value: Any, name: str) -> Decimal:
    if isinstance(value, bool):
        raise TypeError(f"{name} must be numeric")
    result = value if isinstance(value, Decimal) else Decimal(str(value))
    if not result.is_finite():
        raise ValueError(f"{name} must be finite")
    return result


def _ema(values: Sequence[Decimal], period: int) -> list[Decimal | None]:
    if len(values) < period:
        return [None] * len(values)
    result: list[Decimal | None] = [None] * (period - 1)
    current = sum(values[:period], ZERO) / Decimal(period)
    result.append(current)
    alpha = Decimal(2) / Decimal(period + 1)
    for value in values[period:]:
        current = (value - current) * alpha + current
        result.append(current)
    return result


def _rsi(values: Sequence[Decimal], period: int = 14) -> Decimal | None:
    if len(values) <= period:
        return None
    gains = [max(values[i] - values[i - 1], ZERO) for i in range(1, len(values))]
    losses = [max(values[i - 1] - values[i], ZERO) for i in range(1, len(values))]
    avg_gain = sum(gains[:period], ZERO) / Decimal(period)
    avg_loss = sum(losses[:period], ZERO) / Decimal(period)
    for gain, loss in zip(gains[period:], losses[period:]):
        avg_gain = (avg_gain * Decimal(period - 1) + gain) / Decimal(period)
        avg_loss = (avg_loss * Decimal(period - 1) + loss) / Decimal(period)
    if avg_loss == ZERO:
        return Decimal(100) if avg_gain > ZERO else Decimal(50)
    relative_strength = avg_gain / avg_loss
    return Decimal(100) - Decimal(100) / (ONE + relative_strength)


def _atr(
    highs: Sequence[Decimal],
    lows: Sequence[Decimal],
    closes: Sequence[Decimal],
    period: int = 14,
) -> Decimal | None:
    if len(closes) <= period:
        return None
    ranges: list[Decimal] = []
    for index in range(1, len(closes)):
        ranges.append(max(
            highs[index] - lows[index],
            abs(highs[index] - closes[index - 1]),
            abs(lows[index] - closes[index - 1]),
        ))
    current = sum(ranges[:period], ZERO) / Decimal(period)
    for value in ranges[period:]:
        current = (current * Decimal(period - 1) + value) / Decimal(period)
    return current


@dataclass(frozen=True, slots=True)
class IndicatorSnapshot:
    ema_fast_previous: Decimal
    ema_fast: Decimal
    ema_slow_previous: Decimal
    ema_slow: Decimal
    rsi: Decimal
    atr: Decimal
    close: Decimal

    @property
    def crossed_up(self) -> bool:
        return self.ema_fast_previous <= self.ema_slow_previous and self.ema_fast > self.ema_slow

    @property
    def crossed_down(self) -> bool:
        return self.ema_fast_previous >= self.ema_slow_previous and self.ema_fast < self.ema_slow


def calculate_indicators(candles: Sequence[Sequence[Any]]) -> IndicatorSnapshot:
    """Calculate indicators from closed OHLCV rows only; caller removes the live candle."""
    if len(candles) < 52:
        raise ValueError("at least 52 closed 5-minute candles are required")
    highs = [_d(row[2], "high") for row in candles]
    lows = [_d(row[3], "low") for row in candles]
    closes = [_d(row[4], "close") for row in candles]
    if any(value <= ZERO for value in closes) or any(
        highs[i] < max(lows[i], closes[i]) for i in range(len(candles))
    ):
        raise ValueError("invalid OHLCV candle values")
    fast = _ema(closes, 20)
    slow = _ema(closes, 50)
    rsi = _rsi(closes, 14)
    atr = _atr(highs, lows, closes, 14)
    if any(value is None for value in (fast[-2], fast[-1], slow[-2], slow[-1], rsi, atr)):
        raise ValueError("indicator warm-up is incomplete")
    assert fast[-2] is not None and fast[-1] is not None
    assert slow[-2] is not None and slow[-1] is not None
    assert rsi is not None and atr is not None
    if atr <= ZERO:
        raise ValueError("ATR must be positive")
    return IndicatorSnapshot(
        ema_fast_previous=fast[-2],
        ema_fast=fast[-1],
        ema_slow_previous=slow[-2],
        ema_slow=slow[-1],
        rsi=rsi,
        atr=atr,
        close=closes[-1],
    )


class EmaRsiAtrSpotStrategy:
    """Long-only EMA20/EMA50 crossover with RSI filter and attached 1.5 ATR / 2R exits."""

    strategy_id = "ema20-ema50-rsi14-atr14-v1"

    def __init__(self, max_order_notional: Decimal = Decimal("10")) -> None:
        self.max_order_notional = _d(max_order_notional, "max_order_notional")
        if self.max_order_notional < Decimal("5") or self.max_order_notional > Decimal("10"):
            raise ValueError("max_order_notional must be between 5 and 10 USDT")

    async def propose(self, market_snapshot: Mapping[str, object]) -> Sequence[SignalProposal]:
        symbol = market_snapshot.get("symbol")
        candles = market_snapshot.get("candles")
        if not isinstance(symbol, str) or not symbol:
            raise ValueError("market snapshot symbol is required")
        if not isinstance(candles, Sequence) or isinstance(candles, (str, bytes)):
            raise TypeError("market snapshot candles must be a sequence")
        indicators = calculate_indicators(candles)
        price = _d(market_snapshot.get("mark_price"), "mark_price")
        position_quantity = _d(market_snapshot.get("position_quantity", ZERO), "position_quantity")
        if price <= ZERO or position_quantity < ZERO:
            raise ValueError("mark price must be positive and position quantity non-negative")

        if position_quantity > ZERO:
            if not indicators.crossed_down:
                return ()
            return (SignalProposal(
                instrument_id=symbol,
                side=Side.SELL,
                proposed_quantity=position_quantity,
                confidence=Decimal("0.70"),
                model_id=self.strategy_id,
                feature_timestamp=datetime.now(timezone.utc),
                rationale="EMA20 crossed below EMA50; close the existing Spot long",
            ),)

        if not indicators.crossed_up or not Decimal(50) <= indicators.rsi <= Decimal(70):
            return ()

        if market_snapshot.get("ask") is None:
            return ()
        entry_price = _d(market_snapshot.get("ask"), "ask")
        if entry_price <= ZERO:
            return ()
        stop_loss = entry_price - Decimal("1.5") * indicators.atr
        take_profit = entry_price + Decimal(3) * indicators.atr
        if stop_loss <= ZERO:
            return ()
        equity = _d(market_snapshot.get("equity"), "equity")
        available_quote = _d(market_snapshot.get("available_quote"), "available_quote")
        if equity <= ZERO or available_quote <= ZERO:
            return ()
        risk_quantity = equity * Decimal("0.01") / (entry_price - stop_loss)
        order_cap_quantity = self.max_order_notional / entry_price
        equity_cap_quantity = equity * Decimal("0.20") / entry_price
        # Leave a small reserve for venue fees and rounding; never spend the full free balance.
        cash_cap_quantity = available_quote * Decimal("0.995") / entry_price
        quantity = min(
            risk_quantity,
            order_cap_quantity,
            equity_cap_quantity,
            cash_cap_quantity,
        )
        if quantity <= ZERO:
            return ()
        return (SignalProposal(
            instrument_id=symbol,
            side=Side.BUY,
            proposed_quantity=quantity,
            confidence=Decimal("0.60"),
            model_id=self.strategy_id,
            feature_timestamp=datetime.now(timezone.utc),
            rationale=(
                "EMA20 crossed above EMA50 and RSI14 is between 50 and 70; "
                "attach a 1.5 ATR stop and 2R take-profit"
            ),
            stop_loss_price=stop_loss,
            take_profit_price=take_profit,
            order_type="limit",
            limit_price=entry_price,
            time_in_force="IOC",
        ),)
