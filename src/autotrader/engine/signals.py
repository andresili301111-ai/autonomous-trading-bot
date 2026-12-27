"""Strategy/ML proposals and risk-issued execution authorizations."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from autotrader.contracts import Side


class AccountMode(StrEnum):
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
    proposal_id: UUID = uuid4()

    def __post_init__(self) -> None:
        if not self.instrument_id.strip() or not self.model_id.strip():
            raise ValueError("instrument_id and model_id are required")
        if not self.proposed_quantity.is_finite() or self.proposed_quantity <= 0:
            raise ValueError("proposed_quantity must be finite and positive")
        if not self.confidence.is_finite() or not Decimal(0) <= self.confidence <= Decimal(1):
            raise ValueError("confidence must be between 0 and 1")
        if self.feature_timestamp.tzinfo is None or self.feature_timestamp.utcoffset() is None:
            raise ValueError("feature_timestamp must be timezone-aware")


@dataclass(frozen=True, slots=True)
class ExecutionAuthorization:
    """Only this risk-issued capability may cross into the execution coordinator."""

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
        if self.approved_quantity <= 0 or not self.approved_quantity.is_finite():
            raise ValueError("approved_quantity must be finite and positive")
        if self.expires_at <= self.issued_at:
            raise ValueError("authorization must expire after issuance")
        if not self.risk_policy_version.strip():
            raise ValueError("risk_policy_version is required")

    @classmethod
    def issue(cls, proposal: SignalProposal, quantity: Decimal, policy_version: str,
              ttl_seconds: int = 5) -> "ExecutionAuthorization":
        now = datetime.now(timezone.utc)
        if ttl_seconds < 1:
            raise ValueError("ttl_seconds must be positive")
        return cls(proposal.proposal_id, proposal.instrument_id, proposal.side, quantity,
                   AccountMode.DEMO, now, now.replace(microsecond=now.microsecond) +
                   __import__("datetime").timedelta(seconds=ttl_seconds), uuid4(), policy_version)

