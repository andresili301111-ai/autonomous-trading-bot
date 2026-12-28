"""Versioned, deeply immutable event envelope and canonical event types."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from types import MappingProxyType
from typing import Any
from uuid import UUID, uuid4


class EventType(str, Enum):
    MARKET_DATA = "market.data"
    SIGNAL_PROPOSED = "strategy.signal_proposed"
    RISK_APPROVED = "risk.approved"
    RISK_REJECTED = "risk.rejected"
    ORDER_SUBMITTED = "execution.order_submitted"
    ORDER_ACKNOWLEDGED = "execution.order_acknowledged"
    ORDER_PARTIALLY_FILLED = "execution.order_partially_filled"
    ORDER_FILLED = "execution.order_filled"
    ORDER_REJECTED = "execution.order_rejected"
    ORDER_CANCELLED = "execution.order_cancelled"
    ORDER_CANCEL_UNKNOWN = "execution.order_cancel_unknown"
    ORDER_UNKNOWN = "execution.order_unknown"
    ORDER_PROTECTION_REQUESTED = "execution.order_protection_requested"
    ORDER_PROTECTION_DISCOVERED = "execution.order_protection_discovered"
    RECONCILIATION_STARTED = "portfolio.reconciliation_started"
    RECONCILIATION_COMPLETED = "portfolio.reconciliation_completed"
    RECONCILIATION_FAILED = "portfolio.reconciliation_failed"
    ACCOUNT_BALANCE_SNAPSHOT = "portfolio.account_balance_snapshot"
    ENGINE_HEALTH_CHANGED = "operations.engine_health_changed"
    EMERGENCY_STOP = "risk.emergency_stop"


def _freeze(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, (list, tuple)):
        return tuple(_freeze(item) for item in value)
    if isinstance(value, (set, frozenset)):
        return frozenset(_freeze(item) for item in value)
    return value


@dataclass(frozen=True, slots=True)
class EventEnvelope:
    event_type: EventType
    source: str
    payload: Mapping[str, Any]
    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    event_id: UUID = field(default_factory=uuid4)
    schema_version: int = 1
    received_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    correlation_id: UUID | None = None
    causation_id: UUID | None = None
    venue: str | None = None
    instrument_id: str | None = None

    def __post_init__(self) -> None:
        if self.schema_version < 1:
            raise ValueError("schema_version must be positive")
        if not isinstance(self.source, str) or not self.source.strip():
            raise ValueError("source must not be empty")
        if not isinstance(self.event_type, EventType):
            raise TypeError("event_type must be an EventType")
        if not isinstance(self.payload, Mapping):
            raise TypeError("payload must be a mapping")
        for name in ("occurred_at", "received_at"):
            value = getattr(self, name)
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError(f"{name} must be timezone-aware")
        object.__setattr__(self, "payload", _freeze(self.payload))
