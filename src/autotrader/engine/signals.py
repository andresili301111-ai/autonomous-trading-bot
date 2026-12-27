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

    def __post_init__(self) -> None:
        if not self.instrument_id.strip() or not self.model_id.strip():
            raise ValueError("instrument_id and model_id are required")
        if not self.proposed_quantity.is_finite() or self.proposed_quantity <= 0:
            raise ValueError("proposed_quantity must be finite and positive")
        if not self.confidence.is_finite() or not Decimal(0) <= self.confidence <= Decimal(1):
            raise ValueError("confidence must be between 0 and 1")
        if self.feature_timestamp.tzinfo is None or self.feature_timestamp.utcoffset() is None:
            raise ValueError("feature_timestamp must be timezone-aware")
        if not self.rationale.strip():
            raise ValueError("rationale is required")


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

    def __post_init__(self) -> None:
        if self.account_mode is not AccountMode.DEMO:
            raise ValueError("only Demo authorizations are supported")
        if not self.approved_quantity.is_finite() or self.approved_quantity <= 0:
            raise ValueError("approved_quantity must be finite and positive")
        if self.issued_at.tzinfo is None or self.issued_at.utcoffset() is None:
            raise ValueError("issued_at must be timezone-aware")
        if self.expires_at.tzinfo is None or self.expires_at.utcoffset() is None:
            raise ValueError("expires_at must be timezone-aware")
        if self.expires_at <= self.issued_at:
            raise ValueError("authorization must expire after issuance")
        if not self.risk_policy_version.strip():
            raise ValueError("risk_policy_version is required")

    @classmethod
    def issue(cls, proposal: SignalProposal, quantity: Decimal, policy_version: str,
              ttl_seconds: int = 5) -> ExecutionAuthorization:
        now = datetime.now(timezone.utc)
        if ttl_seconds < 1:
            raise ValueError("ttl_seconds must be positive")
        return cls(proposal.proposal_id, proposal.instrument_id, proposal.side, quantity,
                   AccountMode.DEMO, now, now + timedelta(seconds=ttl_seconds), uuid4(), policy_version)
