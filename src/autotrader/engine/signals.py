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

    @classmethod
    def issue(cls, proposal: SignalProposal, quantity: Decimal, policy_version: str,
              ttl_seconds: int = 5) -> ExecutionAuthorization:
        if not isinstance(quantity, Decimal) or not quantity.is_finite() or quantity <= 0:
            raise ValueError("authorization quantity must be a finite positive Decimal")
        if quantity > proposal.proposed_quantity:
            raise ValueError("authorization quantity cannot exceed proposal quantity")
        now = datetime.now(timezone.utc)
        if ttl_seconds < 1:
            raise ValueError("ttl_seconds must be positive")
        return cls(proposal.proposal_id, proposal.instrument_id, proposal.side, quantity,
                   AccountMode.DEMO, now, now + timedelta(seconds=ttl_seconds), uuid4(),
                   policy_version, proposal.stop_loss_price)
