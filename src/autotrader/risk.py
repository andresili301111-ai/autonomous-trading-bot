"""Deterministic pre-trade risk checks and stop-distance position sizing.

This module is deliberately venue-neutral. Limits are explicit inputs; no
instrument, account, leverage, or strategy defaults are inferred.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_FLOOR
from enum import Enum

from autotrader.contracts import OrderIntent, Side

ZERO = Decimal("0")
ONE = Decimal("1")


def _finite_positive(name: str, value: Decimal) -> None:
    if not value.is_finite() or value <= ZERO:
        raise ValueError(f"{name} must be finite and positive")


def _finite_fraction(name: str, value: Decimal) -> None:
    if not value.is_finite() or not ZERO < value < ONE:
        raise ValueError(f"{name} must be finite and between 0 and 1")


class TradingState(str, Enum):
    ACTIVE = "active"
    REDUCING = "reducing"
    HALTED = "halted"


@dataclass(frozen=True, slots=True)
class RiskLimits:
    """All limits must be supplied by the account/operator, never guessed."""

    max_order_notional: Decimal
    max_position_notional: Decimal
    max_daily_loss_fraction: Decimal
    max_drawdown_fraction: Decimal
    max_open_positions: int

    def __post_init__(self) -> None:
        _finite_positive("max_order_notional", self.max_order_notional)
        _finite_positive("max_position_notional", self.max_position_notional)
        _finite_fraction("max_daily_loss_fraction", self.max_daily_loss_fraction)
        _finite_fraction("max_drawdown_fraction", self.max_drawdown_fraction)
        if self.max_open_positions < 1:
            raise ValueError("max_open_positions must be at least 1")


@dataclass(frozen=True, slots=True)
class RiskSnapshot:
    equity: Decimal
    day_start_equity: Decimal
    peak_equity: Decimal
    current_position_quantity: Decimal
    mark_price: Decimal
    open_positions_count: int
    contract_multiplier: Decimal

    def __post_init__(self) -> None:
        if not self.equity.is_finite():
            raise ValueError("equity must be finite")
        _finite_positive("day_start_equity", self.day_start_equity)
        _finite_positive("peak_equity", self.peak_equity)
        _finite_positive("mark_price", self.mark_price)
        _finite_positive("contract_multiplier", self.contract_multiplier)
        if self.peak_equity < self.equity:
            raise ValueError("peak_equity cannot be below current equity")
        if (
            not self.current_position_quantity.is_finite()
            or self.current_position_quantity < ZERO
        ):
            raise ValueError("current_position_quantity must be finite and non-negative")
        if self.open_positions_count < 0:
            raise ValueError("open_positions_count must be non-negative")


@dataclass(frozen=True, slots=True)
class RiskDecision:
    allowed: bool
    state: TradingState
    reason: str


class RiskManager:
    """Checks long-only proposed intents against explicit account limits."""

    def __init__(self, limits: RiskLimits) -> None:
        self.limits = limits

    def evaluate(self, intent: OrderIntent, snapshot: RiskSnapshot) -> RiskDecision:
        if snapshot.equity <= ZERO:
            return RiskDecision(False, TradingState.HALTED, "equity is not positive")

        order_notional = (
            intent.quantity * snapshot.mark_price * snapshot.contract_multiplier
        )
        if order_notional > self.limits.max_order_notional:
            return RiskDecision(False, TradingState.ACTIVE, "maximum order notional exceeded")

        daily_loss = max(
            ZERO,
            (snapshot.day_start_equity - snapshot.equity) / snapshot.day_start_equity,
        )
        drawdown = max(
            ZERO,
            (snapshot.peak_equity - snapshot.equity) / snapshot.peak_equity,
        )
        if daily_loss >= self.limits.max_daily_loss_fraction:
            state = TradingState.REDUCING
            if intent.side is Side.SELL and intent.quantity <= snapshot.current_position_quantity:
                return RiskDecision(True, state, "daily loss limit reached; position reduction only")
            return RiskDecision(False, state, "daily loss limit reached")
        if drawdown >= self.limits.max_drawdown_fraction:
            state = TradingState.REDUCING
            if intent.side is Side.SELL and intent.quantity <= snapshot.current_position_quantity:
                return RiskDecision(True, state, "drawdown limit reached; position reduction only")
            return RiskDecision(False, state, "drawdown limit reached")

        if intent.side is Side.SELL:
            if intent.quantity > snapshot.current_position_quantity:
                return RiskDecision(False, TradingState.ACTIVE, "short exposure is not permitted")
            return RiskDecision(True, TradingState.ACTIVE, "position reduction approved")

        if snapshot.current_position_quantity == ZERO and (
            snapshot.open_positions_count >= self.limits.max_open_positions
        ):
            return RiskDecision(False, TradingState.ACTIVE, "maximum open positions reached")

        resulting_notional = (
            snapshot.current_position_quantity + intent.quantity
        ) * snapshot.mark_price * snapshot.contract_multiplier
        if resulting_notional > self.limits.max_position_notional:
            return RiskDecision(False, TradingState.ACTIVE, "maximum position notional exceeded")
        return RiskDecision(True, TradingState.ACTIVE, "pre-trade checks passed")


def size_position_by_stop(
    *,
    equity: Decimal,
    risk_fraction: Decimal,
    entry_price: Decimal,
    stop_price: Decimal,
    contract_multiplier: Decimal,
    estimated_round_trip_cost_per_unit: Decimal,
    lot_step: Decimal,
) -> Decimal:
    """Return a quantity rounded down to lot_step using an explicit risk budget.

    This long-only estimate is not a guaranteed maximum loss: gaps and execution
    slippage can make realized losses larger than the planned stop risk.
    """
    _finite_positive("equity", equity)
    _finite_fraction("risk_fraction", risk_fraction)
    _finite_positive("entry_price", entry_price)
    _finite_positive("stop_price", stop_price)
    _finite_positive("contract_multiplier", contract_multiplier)
    _finite_positive("lot_step", lot_step)
    if stop_price >= entry_price:
        raise ValueError("long stop price must be below entry price")
    if (
        not estimated_round_trip_cost_per_unit.is_finite()
        or estimated_round_trip_cost_per_unit < ZERO
    ):
        raise ValueError("estimated_round_trip_cost_per_unit must be finite and non-negative")

    stop_distance = (entry_price - stop_price) * contract_multiplier
    risk_per_unit = stop_distance + estimated_round_trip_cost_per_unit
    risk_budget = equity * risk_fraction
    raw_quantity = risk_budget / risk_per_unit
    steps = (raw_quantity / lot_step).to_integral_value(rounding=ROUND_FLOOR)
    return steps * lot_step
