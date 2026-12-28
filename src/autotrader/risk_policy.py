"""Independent, fail-closed portfolio risk policy for Demo order proposals."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal

from autotrader.contracts import Side
from autotrader.engine.signals import SignalProposal

ZERO = Decimal(0)
ONE = Decimal(1)


def _positive(name: str, value: Decimal) -> None:
    if not isinstance(value, Decimal) or not value.is_finite() or value <= ZERO:
        raise ValueError(f"{name} must be a finite positive Decimal")


@dataclass(frozen=True, slots=True)
class PortfolioRiskLimits:
    max_leverage: Decimal = Decimal(2)
    max_order_notional: Decimal = Decimal(100)
    max_position_notional: Decimal = Decimal(200)
    max_total_exposure: Decimal = Decimal(500)
    max_daily_loss_fraction: Decimal = Decimal("0.03")
    max_drawdown_fraction: Decimal = Decimal("0.10")
    max_position_risk_fraction: Decimal = Decimal("0.01")
    max_open_positions: int = 3
    max_order_equity_fraction: Decimal = Decimal("0.20")
    max_market_data_age_seconds: int = 10
    max_account_state_age_seconds: int = 5

    def __post_init__(self) -> None:
        for name in ("max_leverage", "max_order_notional", "max_position_notional", "max_total_exposure"):
            _positive(name, getattr(self, name))
        for name in ("max_daily_loss_fraction", "max_drawdown_fraction", "max_position_risk_fraction", "max_order_equity_fraction"):
            value = getattr(self, name)
            if not isinstance(value, Decimal) or not value.is_finite() or not ZERO < value < ONE:
                raise ValueError(f"{name} must be a Decimal between zero and one")
        integer_limits = (
            self.max_open_positions,
            self.max_market_data_age_seconds,
            self.max_account_state_age_seconds,
        )
        if any(not isinstance(value, int) or isinstance(value, bool) or value < 1
               for value in integer_limits):
            raise ValueError("position and market-data limits must be positive integers")


@dataclass(frozen=True, slots=True)
class AccountRiskSnapshot:
    instrument_id: str
    equity: Decimal
    available_margin: Decimal
    gross_exposure: Decimal
    current_instrument_exposure: Decimal
    current_instrument_quantity: Decimal
    open_positions: int
    leverage: Decimal
    daily_start_equity: Decimal
    peak_equity: Decimal
    mark_price: Decimal
    contract_multiplier: Decimal
    market_data_at: datetime
    account_state_at: datetime
    account_mode: str = "demo"
    trading_enabled: bool = True
    emergency_stop: bool = False
    market_metadata: Mapping[str, object] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.instrument_id, str) or not self.instrument_id.strip():
            raise ValueError("instrument_id is required")
        for name in ("equity", "available_margin", "mark_price", "contract_multiplier", "daily_start_equity", "peak_equity", "leverage"):
            _positive(name, getattr(self, name))
        for name in ("gross_exposure", "current_instrument_exposure", "current_instrument_quantity"):
            value = getattr(self, name)
            if not isinstance(value, Decimal) or not value.is_finite() or value < ZERO:
                raise ValueError(f"{name} must be a finite non-negative Decimal")
        if not isinstance(self.open_positions, int) or isinstance(self.open_positions, bool) or self.open_positions < 0:
            raise ValueError("open_positions must be a non-negative integer")
        if self.peak_equity < self.equity:
            raise ValueError("peak_equity cannot be below current equity")
        if self.current_instrument_exposure > self.gross_exposure:
            raise ValueError("current instrument exposure cannot exceed gross portfolio exposure")
        # This risk policy's notional model is mark * quantity * multiplier.
        # Reject inconsistent account snapshots rather than allowing understated
        # position exposure to bypass order and portfolio caps.
        expected_exposure = (
            self.current_instrument_quantity * self.mark_price * self.contract_multiplier
        )
        if self.current_instrument_exposure != expected_exposure:
            raise ValueError(
                "current instrument exposure must equal quantity * mark price * contract multiplier"
            )
        if self.current_instrument_quantity > ZERO and self.open_positions < 1:
            raise ValueError("a non-zero current instrument quantity requires an open position")
        if self.market_metadata is not None and not isinstance(self.market_metadata, Mapping):
            raise TypeError("market_metadata must be a mapping when supplied")
        if not isinstance(self.trading_enabled, bool) or not isinstance(self.emergency_stop, bool):
            raise TypeError("trading_enabled and emergency_stop must be booleans")
        for name in ("market_data_at", "account_state_at"):
            value = getattr(self, name)
            if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
                raise ValueError(f"{name} must be a timezone-aware datetime")


@dataclass(frozen=True, slots=True)
class PolicyDecision:
    allowed: bool
    approved_quantity: Decimal
    reason: str
    policy_version: str


class PortfolioRiskPolicy:
    """No ML-controlled input can relax these operator-owned limits."""

    def __init__(self, limits: PortfolioRiskLimits, *, version: str = "risk-v1") -> None:
        if not isinstance(limits, PortfolioRiskLimits):
            raise TypeError("limits must be PortfolioRiskLimits")
        if not isinstance(version, str) or not version.strip():
            raise ValueError("policy version is required")
        self.limits = limits
        self.version = version

    def evaluate(self, proposal: SignalProposal, snapshot: AccountRiskSnapshot) -> PolicyDecision:
        reject = lambda reason: PolicyDecision(False, ZERO, reason, self.version)
        if not isinstance(snapshot, AccountRiskSnapshot):
            return reject("invalid or missing account risk snapshot")
        if not isinstance(proposal, SignalProposal):
            return reject("invalid or missing signal proposal")
        if proposal.instrument_id != snapshot.instrument_id:
            return reject("risk snapshot instrument does not match signal instrument")
        if not isinstance(proposal.side, Side):
            return reject("invalid proposal side")
        if snapshot.account_mode != "demo":
            return reject("non-Demo account mode rejected")
        if snapshot.emergency_stop:
            return reject("emergency stop is active")
        if not snapshot.trading_enabled:
            return reject("trading is disabled")
        now = datetime.now(timezone.utc)
        market_age = (now - snapshot.market_data_at).total_seconds()
        signal_age = (now - proposal.feature_timestamp).total_seconds()
        account_age = (now - snapshot.account_state_at).total_seconds()
        if market_age < -1 or market_age > self.limits.max_market_data_age_seconds:
            return reject("market data is stale or timestamp is in the future")
        if signal_age < -1 or signal_age > self.limits.max_market_data_age_seconds:
            return reject("signal features are stale or timestamp is in the future")
        if account_age < -1 or account_age > self.limits.max_account_state_age_seconds:
            return reject("account risk snapshot is stale or timestamp is in the future")
        if proposal.leverage is not None and proposal.leverage > self.limits.max_leverage:
            return reject("requested order leverage exceeds configured maximum")
        daily_loss = max(ZERO, (snapshot.daily_start_equity - snapshot.equity) / snapshot.daily_start_equity)
        drawdown = max(ZERO, (snapshot.peak_equity - snapshot.equity) / snapshot.peak_equity)
        if daily_loss >= self.limits.max_daily_loss_fraction or drawdown >= self.limits.max_drawdown_fraction:
            if proposal.side is Side.SELL and proposal.proposed_quantity <= snapshot.current_instrument_quantity:
                return PolicyDecision(True, proposal.proposed_quantity, "loss threshold: reduce-only", self.version)
            return reject("daily loss or drawdown limit reached; reduce-only mode")
        if proposal.side is Side.SELL:
            if proposal.proposed_quantity > snapshot.current_instrument_quantity:
                return reject("sell would increase or reverse exposure; shorting not authorized by this policy")
            return PolicyDecision(True, proposal.proposed_quantity, "position reduction approved", self.version)
        if snapshot.leverage > self.limits.max_leverage:
            return reject("account leverage exceeds configured maximum")
        if snapshot.open_positions >= self.limits.max_open_positions and snapshot.current_instrument_quantity == ZERO:
            return reject("maximum open positions reached")
        if proposal.stop_loss_price is None:
            return reject("a proposal-specific stop-loss price is required for new long exposure")
        if proposal.take_profit_price is not None and (
            proposal.take_profit_price <= snapshot.mark_price
            or proposal.take_profit_price <= proposal.stop_loss_price
        ):
            return reject("take-profit trigger must be above the current market and stop-loss")
        order_price = proposal.limit_price or snapshot.mark_price
        stop_loss_ceiling = min(order_price, snapshot.mark_price)
        if proposal.stop_loss_price >= stop_loss_ceiling:
            return reject("long stop-loss must be below both the limit price and current market reference")
        unit_notional = order_price * snapshot.contract_multiplier
        requested_notional = proposal.proposed_quantity * unit_notional
        if requested_notional > self.limits.max_order_notional:
            return reject("maximum order notional exceeded")
        if requested_notional > snapshot.equity * self.limits.max_order_equity_fraction:
            return reject("order exceeds equity fraction cap")
        resulting_position = snapshot.current_instrument_exposure + requested_notional
        if resulting_position > self.limits.max_position_notional:
            return reject("maximum position notional exceeded")
        if snapshot.gross_exposure + requested_notional > self.limits.max_total_exposure:
            return reject("maximum portfolio exposure exceeded")
        stop_risk = proposal.proposed_quantity * (order_price - proposal.stop_loss_price) * snapshot.contract_multiplier
        if stop_risk > snapshot.equity * self.limits.max_position_risk_fraction:
            return reject("position stop-loss risk exceeds equity risk cap")
        required_margin = requested_notional / snapshot.leverage
        if required_margin > snapshot.available_margin:
            return reject("insufficient available margin at current account leverage")
        return PolicyDecision(True, proposal.proposed_quantity, "all independent risk checks passed", self.version)
