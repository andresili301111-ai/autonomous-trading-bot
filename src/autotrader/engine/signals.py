"""Strategy/ML proposals and risk-issued execution authorizations."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from enum import Enum
from uuid import UUID, uuid4

from autotrader.contracts import Side


class AccountMode(str, Enum):
    DEMO = "demo"


def _valid_side(side: object) -> bool:
    return isinstance(side, Side) and side in (Side.BUY, Side.SELL)


def _validate_order_parameters(
    *,
    order_type: str,
    limit_price: Decimal | None,
    time_in_force: str,
    post_only: bool,
    reduce_only: bool,
    position_mode: str,
    position_side: str,
    leverage: Decimal | None,
    margin_mode: str,
) -> None:
    if order_type not in {"market", "limit"}:
        raise ValueError("order_type must be market or limit")
    if order_type == "limit":
        if not isinstance(limit_price, Decimal) or not limit_price.is_finite() or limit_price <= 0:
            raise ValueError("limit orders require a finite positive Decimal limit_price")
    elif limit_price is not None:
        raise ValueError("market orders must not specify limit_price")
    if time_in_force not in {"GTC", "IOC", "FOK", "PO"}:
        raise ValueError("time_in_force must be GTC, IOC, FOK or PO")
    if order_type == "market" and time_in_force != "GTC":
        raise ValueError("market orders only support the default GTC setting")
    if not isinstance(post_only, bool):
        raise TypeError("post_only must be a boolean")
    if post_only and order_type != "limit":
        raise ValueError("post_only is only valid for limit orders")
    if not isinstance(reduce_only, bool):
        raise TypeError("reduce_only must be a boolean")
    if position_mode not in {"one_way", "hedged"}:
        raise ValueError("position_mode must be one_way or hedged")
    if position_side not in {"BOTH", "LONG", "SHORT"}:
        raise ValueError("position_side must be BOTH, LONG or SHORT")
    if position_mode == "one_way" and position_side != "BOTH":
        raise ValueError("one-way position mode requires position_side BOTH")
    if position_mode == "hedged" and position_side == "BOTH":
        raise ValueError("hedged position mode requires LONG or SHORT position_side")
    if leverage is not None:
        if not isinstance(leverage, Decimal) or not leverage.is_finite() or leverage <= 0:
            raise ValueError("leverage must be a finite positive Decimal")
        if leverage != leverage.to_integral_value():
            raise ValueError("leverage must be a whole-number Decimal")
    if margin_mode not in {"cross", "isolated"}:
        raise ValueError("margin_mode must be cross or isolated")


@dataclass(frozen=True, slots=True)
class SignalProposal:
    instrument_id: str
    side: Side
    proposed_quantity: Decimal
    confidence: Decimal
    model_id: str
    feature_timestamp: datetime
    rationale: str
    proposal_id: UUID = field(default_factory=uuid4)
    stop_loss_price: Decimal | None = None
    take_profit_price: Decimal | None = None
    order_type: str = "market"
    limit_price: Decimal | None = None
    time_in_force: str = "GTC"
    post_only: bool = False
    reduce_only: bool = False
    position_mode: str = "one_way"
    position_side: str = "BOTH"
    leverage: Decimal | None = None
    margin_mode: str = "cross"

    def __post_init__(self) -> None:
        if not isinstance(self.instrument_id, str) or not self.instrument_id.strip():
            raise ValueError("instrument_id is required")
        if not isinstance(self.model_id, str) or not self.model_id.strip():
            raise ValueError("model_id is required")
        if not _valid_side(self.side):
            raise ValueError("side must be Side.BUY or Side.SELL")
        if not isinstance(self.proposed_quantity, Decimal) or not self.proposed_quantity.is_finite() or self.proposed_quantity <= 0:
            raise ValueError("proposed_quantity must be a finite positive Decimal")
        if not isinstance(self.confidence, Decimal) or not self.confidence.is_finite() or not Decimal(0) <= self.confidence <= Decimal(1):
            raise ValueError("confidence must be a Decimal between 0 and 1")
        if not isinstance(self.feature_timestamp, datetime) or self.feature_timestamp.tzinfo is None or self.feature_timestamp.utcoffset() is None:
            raise ValueError("feature_timestamp must be timezone-aware")
        if not isinstance(self.rationale, str) or not self.rationale.strip():
            raise ValueError("rationale is required")
        if self.stop_loss_price is not None and (
            not isinstance(self.stop_loss_price, Decimal)
            or not self.stop_loss_price.is_finite()
            or self.stop_loss_price <= 0
        ):
            raise ValueError("stop_loss_price must be a finite positive Decimal")
        if self.take_profit_price is not None:
            if (
                not isinstance(self.take_profit_price, Decimal)
                or not self.take_profit_price.is_finite()
                or self.take_profit_price <= 0
            ):
                raise ValueError("take_profit_price must be a finite positive Decimal")
            if self.stop_loss_price is None or self.take_profit_price <= self.stop_loss_price:
                raise ValueError("take_profit_price must be above a defined stop_loss_price")
        _validate_order_parameters(
            order_type=self.order_type,
            limit_price=self.limit_price,
            time_in_force=self.time_in_force,
            post_only=self.post_only,
            reduce_only=self.reduce_only,
            position_mode=self.position_mode,
            position_side=self.position_side,
            leverage=self.leverage,
            margin_mode=self.margin_mode,
        )


@dataclass(frozen=True, slots=True)
class ExecutionAuthorization:
    """Short-lived Demo-scoped decision produced only after risk evaluation."""

    proposal_id: UUID
    instrument_id: str
    side: Side
    approved_quantity: Decimal
    account_mode: AccountMode
    issued_at: datetime
    expires_at: datetime
    authorization_id: UUID
    risk_policy_version: str
    stop_loss_price: Decimal | None = None
    take_profit_price: Decimal | None = None
    order_type: str = "market"
    limit_price: Decimal | None = None
    time_in_force: str = "GTC"
    post_only: bool = False
    reduce_only: bool = False
    position_mode: str = "one_way"
    position_side: str = "BOTH"
    leverage: Decimal | None = None
    margin_mode: str = "cross"
    reference_price: Decimal | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.proposal_id, UUID) or not isinstance(self.authorization_id, UUID):
            raise TypeError("authorization identifiers must be UUIDs")
        if not isinstance(self.instrument_id, str) or not self.instrument_id.strip():
            raise ValueError("instrument_id is required")
        if not _valid_side(self.side):
            raise ValueError("side must be Side.BUY or Side.SELL")
        if self.account_mode is not AccountMode.DEMO:
            raise ValueError("only Demo authorizations are supported")
        if not isinstance(self.approved_quantity, Decimal) or not self.approved_quantity.is_finite() or self.approved_quantity <= 0:
            raise ValueError("approved_quantity must be a finite positive Decimal")
        if self.issued_at.tzinfo is None or self.issued_at.utcoffset() is None:
            raise ValueError("issued_at must be timezone-aware")
        if self.expires_at.tzinfo is None or self.expires_at.utcoffset() is None:
            raise ValueError("expires_at must be timezone-aware")
        if self.expires_at <= self.issued_at:
            raise ValueError("authorization must expire after issuance")
        if not isinstance(self.risk_policy_version, str) or not self.risk_policy_version.strip():
            raise ValueError("risk_policy_version is required")
        if self.stop_loss_price is not None and (
            not isinstance(self.stop_loss_price, Decimal)
            or not self.stop_loss_price.is_finite()
            or self.stop_loss_price <= 0
        ):
            raise ValueError("stop_loss_price must be a finite positive Decimal")
        if self.reference_price is not None and (
            not isinstance(self.reference_price, Decimal)
            or not self.reference_price.is_finite()
            or self.reference_price <= 0
        ):
            raise ValueError("reference_price must be a finite positive Decimal")
        if self.take_profit_price is not None:
            if (
                not isinstance(self.take_profit_price, Decimal)
                or not self.take_profit_price.is_finite()
                or self.take_profit_price <= 0
            ):
                raise ValueError("take_profit_price must be a finite positive Decimal")
            if self.stop_loss_price is None or self.take_profit_price <= self.stop_loss_price:
                raise ValueError("take_profit_price must be above a defined stop_loss_price")
        _validate_order_parameters(
            order_type=self.order_type,
            limit_price=self.limit_price,
            time_in_force=self.time_in_force,
            post_only=self.post_only,
            reduce_only=self.reduce_only,
            position_mode=self.position_mode,
            position_side=self.position_side,
            leverage=self.leverage,
            margin_mode=self.margin_mode,
        )

    @classmethod
    def issue(
        cls,
        proposal: SignalProposal,
        quantity: Decimal,
        policy_version: str,
        ttl_seconds: int = 5,
        *,
        reference_price: Decimal | None = None,
    ) -> ExecutionAuthorization:
        if not isinstance(quantity, Decimal) or not quantity.is_finite() or quantity <= 0:
            raise ValueError("authorization quantity must be a finite positive Decimal")
        if quantity > proposal.proposed_quantity:
            raise ValueError("authorization quantity cannot exceed proposal quantity")
        now = datetime.now(timezone.utc)
        if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int) or ttl_seconds < 1:
            raise ValueError("ttl_seconds must be a positive integer")
        return cls(
            proposal_id=proposal.proposal_id,
            instrument_id=proposal.instrument_id,
            side=proposal.side,
            approved_quantity=quantity,
            account_mode=AccountMode.DEMO,
            issued_at=now,
            expires_at=now + timedelta(seconds=ttl_seconds),
            authorization_id=uuid4(),
            risk_policy_version=policy_version,
            stop_loss_price=proposal.stop_loss_price,
            take_profit_price=proposal.take_profit_price,
            order_type=proposal.order_type,
            limit_price=proposal.limit_price,
            time_in_force=proposal.time_in_force,
            post_only=proposal.post_only,
            reduce_only=proposal.reduce_only,
            position_mode=proposal.position_mode,
            position_side=proposal.position_side,
            leverage=proposal.leverage,
            margin_mode=proposal.margin_mode,
            reference_price=reference_price,
        )
