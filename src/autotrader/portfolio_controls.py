"""Pre-trade controls for spot, margin, futures, perpetuals and options.

The engine requires account and instrument values from authenticated venue
responses. It does not estimate missing margin tiers or manufacture portfolio
state. It is a deterministic approval layer, not an order router.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

ZERO = Decimal("0")
ONE = Decimal("1")


class ProductType(str, Enum):
    SPOT = "spot"
    MARGIN = "margin"
    FUTURE = "future"
    PERPETUAL = "perpetual"
    OPTION = "option"


class OrderSide(str, Enum):
    BUY = "buy"
    SELL = "sell"


class RiskMode(str, Enum):
    ACTIVE = "active"
    REDUCE_ONLY = "reduce_only"
    HALTED = "halted"


def _finite(name: str, value: Decimal, *, minimum: Decimal | None = None) -> None:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise ValueError(f"{name} must be a finite Decimal")
    if minimum is not None and value < minimum:
        raise ValueError(f"{name} must be at least {minimum}")


def _fraction(name: str, value: Decimal) -> None:
    _finite(name, value)
    if not ZERO < value < ONE:
        raise ValueError(f"{name} must be between 0 and 1")


@dataclass(frozen=True, slots=True)
class PortfolioRiskPolicy:
    max_order_notional: Decimal
    max_gross_exposure: Decimal
    max_leverage: Decimal
    max_margin_utilization: Decimal
    max_daily_loss_fraction: Decimal
    max_drawdown_fraction: Decimal
    max_abs_delta_notional: Decimal
    max_abs_option_vega: Decimal
    max_abs_option_gamma: Decimal
    max_open_positions: int
    allow_margin: bool
    allow_futures: bool
    allow_perpetuals: bool
    allow_options: bool

    def __post_init__(self) -> None:
        for name in (
            "max_order_notional", "max_gross_exposure", "max_leverage",
            "max_abs_delta_notional", "max_abs_option_vega", "max_abs_option_gamma",
        ):
            _finite(name, getattr(self, name), minimum=Decimal("0.00000001"))
        _fraction("max_margin_utilization", self.max_margin_utilization)
        _fraction("max_daily_loss_fraction", self.max_daily_loss_fraction)
        _fraction("max_drawdown_fraction", self.max_drawdown_fraction)
        if isinstance(self.max_open_positions, bool) or not isinstance(self.max_open_positions, int) or self.max_open_positions < 1:
            raise ValueError("max_open_positions must be a positive integer")
        for name in ("allow_margin", "allow_futures", "allow_perpetuals", "allow_options"):
            if not isinstance(getattr(self, name), bool):
                raise ValueError(f"{name} must be a boolean")


@dataclass(frozen=True, slots=True)
class PortfolioState:
    equity: Decimal
    free_collateral: Decimal
    initial_margin: Decimal
    maintenance_margin: Decimal
    gross_exposure: Decimal
    net_delta_notional: Decimal
    option_vega: Decimal
    option_gamma: Decimal
    daily_loss_fraction: Decimal
    drawdown_fraction: Decimal
    open_positions_count: int

    def __post_init__(self) -> None:
        for name in (
            "equity", "free_collateral", "initial_margin", "maintenance_margin",
            "gross_exposure",
        ):
            _finite(name, getattr(self, name), minimum=ZERO)
        for name in ("net_delta_notional", "option_vega", "option_gamma"):
            _finite(name, getattr(self, name))
        for name in ("daily_loss_fraction", "drawdown_fraction"):
            value = getattr(self, name)
            _finite(name, value)
            if not ZERO <= value <= ONE:
                raise ValueError(f"{name} must be between 0 and 1 inclusive")
        if isinstance(self.open_positions_count, bool) or not isinstance(self.open_positions_count, int) or self.open_positions_count < 0:
            raise ValueError("open_positions_count must be a non-negative integer")


@dataclass(frozen=True, slots=True)
class OrderProposal:
    product: ProductType | str
    side: OrderSide | str
    quantity: Decimal
    order_notional: Decimal
    initial_margin_change: Decimal
    gross_exposure_change: Decimal
    delta_notional_change: Decimal
    option_vega_change: Decimal
    option_gamma_change: Decimal
    current_instrument_quantity: Decimal
    reduce_only: bool
    opens_new_position: bool

    def __post_init__(self) -> None:
        object.__setattr__(self, "product", ProductType(self.product))
        object.__setattr__(self, "side", OrderSide(self.side))
        if not isinstance(self.reduce_only, bool) or not isinstance(self.opens_new_position, bool):
            raise ValueError("reduce_only and opens_new_position must be booleans")
        for name in ("quantity", "order_notional"):
            _finite(name, getattr(self, name), minimum=Decimal("0.00000001"))
        for name in (
            "initial_margin_change", "gross_exposure_change",
            "delta_notional_change", "option_vega_change",
            "option_gamma_change", "current_instrument_quantity",
        ):
            _finite(name, getattr(self, name))


@dataclass(frozen=True, slots=True)
class PreTradeDecision:
    allowed: bool
    mode: RiskMode
    reasons: tuple[str, ...]
    projected_gross_exposure: Decimal
    projected_margin_utilization: Decimal
    projected_delta_notional: Decimal
    projected_option_vega: Decimal
    projected_option_gamma: Decimal


class PortfolioRiskEngine:
    """Fail-closed, venue-neutral pre-trade approval with explicit account state."""

    def __init__(self, policy: PortfolioRiskPolicy) -> None:
        self.policy = policy

    def evaluate(self, proposal: OrderProposal, state: PortfolioState) -> PreTradeDecision:
        reasons: list[str] = []
        if state.equity <= ZERO:
            mode = RiskMode.HALTED
            reasons.append("account equity is not positive")
        elif state.maintenance_margin >= state.equity:
            mode = RiskMode.HALTED
            reasons.append("maintenance margin is at or above account equity")
        elif (
            state.daily_loss_fraction >= self.policy.max_daily_loss_fraction
            or state.drawdown_fraction >= self.policy.max_drawdown_fraction
        ):
            mode = RiskMode.REDUCE_ONLY
        else:
            mode = RiskMode.ACTIVE

        if proposal.product is ProductType.MARGIN and not self.policy.allow_margin:
            reasons.append("margin trading is disabled by policy")
        if proposal.product is ProductType.FUTURE and not self.policy.allow_futures:
            reasons.append("futures trading is disabled by policy")
        if proposal.product is ProductType.PERPETUAL and not self.policy.allow_perpetuals:
            reasons.append("perpetual trading is disabled by policy")
        if proposal.product is ProductType.OPTION and not self.policy.allow_options:
            reasons.append("options trading is disabled by policy")

        projected_gross = state.gross_exposure + proposal.gross_exposure_change
        projected_margin = state.initial_margin + proposal.initial_margin_change
        margin_utilization = projected_margin / state.equity if state.equity > ZERO else ONE
        if projected_gross < ZERO:
            reasons.append("projected gross exposure is inconsistent with current account state")
        if projected_margin < ZERO:
            reasons.append("projected initial margin is inconsistent with current account state")
        projected_delta = state.net_delta_notional + proposal.delta_notional_change
        projected_vega = state.option_vega + proposal.option_vega_change
        projected_gamma = state.option_gamma + proposal.option_gamma_change

        if proposal.order_notional > self.policy.max_order_notional:
            reasons.append("order notional exceeds policy limit")
        if projected_gross > self.policy.max_gross_exposure:
            reasons.append("projected gross exposure exceeds policy limit")
        if margin_utilization > self.policy.max_margin_utilization:
            reasons.append("projected margin utilization exceeds policy limit")
        if proposal.initial_margin_change > state.free_collateral:
            reasons.append("insufficient free collateral for venue-estimated initial margin")
        if state.equity > ZERO and projected_gross / state.equity > self.policy.max_leverage:
            reasons.append("projected gross leverage exceeds policy limit")
        if abs(projected_delta) > self.policy.max_abs_delta_notional:
            reasons.append("projected absolute delta exposure exceeds policy limit")
        if abs(projected_vega) > self.policy.max_abs_option_vega:
            reasons.append("projected absolute option vega exceeds policy limit")
        if abs(projected_gamma) > self.policy.max_abs_option_gamma:
            reasons.append("projected absolute option gamma exceeds policy limit")
        if proposal.opens_new_position and state.open_positions_count >= self.policy.max_open_positions:
            reasons.append("maximum open position count reached")
        signed_quantity = proposal.quantity if proposal.side is OrderSide.BUY else -proposal.quantity
        if proposal.product is ProductType.SPOT and proposal.current_instrument_quantity + signed_quantity < ZERO:
            reasons.append("spot sale exceeds available base-asset inventory")

        signed_order = proposal.quantity if proposal.side is OrderSide.BUY else -proposal.quantity
        reduces_existing = (
            proposal.current_instrument_quantity != ZERO
            and signed_order * proposal.current_instrument_quantity < ZERO
            and abs(signed_order) <= abs(proposal.current_instrument_quantity)
        )
        if proposal.reduce_only and not reduces_existing:
            reasons.append("reduce-only order does not reduce an existing position")
        if proposal.reduce_only:
            if projected_gross > state.gross_exposure:
                reasons.append("reduce-only order increases gross exposure")
            if projected_margin > state.initial_margin:
                reasons.append("reduce-only order increases initial margin")
            if abs(projected_delta) > abs(state.net_delta_notional):
                reasons.append("reduce-only order increases absolute delta exposure")
            if abs(projected_vega) > abs(state.option_vega):
                reasons.append("reduce-only order increases absolute option vega")
            if abs(projected_gamma) > abs(state.option_gamma):
                reasons.append("reduce-only order increases absolute option gamma")
        if mode is RiskMode.HALTED:
            reasons.append("account risk state is halted")
        elif mode is RiskMode.REDUCE_ONLY and (not proposal.reduce_only or not reduces_existing):
            reasons.append("risk mode permits only verified reduce-only orders")

        return PreTradeDecision(
            allowed=not reasons,
            mode=mode,
            reasons=tuple(reasons),
            projected_gross_exposure=projected_gross,
            projected_margin_utilization=margin_utilization,
            projected_delta_notional=projected_delta,
            projected_option_vega=projected_vega,
            projected_option_gamma=projected_gamma,
        )
