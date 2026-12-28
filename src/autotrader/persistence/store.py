"""Transactional SQLAlchemy store for events and venue-neutral trading state."""
from __future__ import annotations

from datetime import datetime
import math
from decimal import Decimal
from enum import Enum
from collections.abc import Mapping
from uuid import UUID

from sqlalchemy import create_engine, select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from autotrader.engine.events import EventEnvelope
from autotrader.persistence.models import (
    Base, FillRecord, OrderRecord, PositionRecord, StoredEvent,
)


def _json_safe(value: object) -> object:
    """Convert supported immutable event payload values into JSON primitives."""
    if isinstance(value, Mapping):
        if not all(isinstance(key, str) for key in value):
            raise TypeError("event payload mapping keys must be strings")
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    if isinstance(value, (set, frozenset)):
        raise TypeError("sets are not supported in persisted event payloads")
    if isinstance(value, (Decimal, UUID)):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("event payload floats must be finite JSON numbers")
        return value
    if value is None or isinstance(value, (str, int, bool)):
        return value
    raise TypeError(f"unsupported event payload value: {type(value).__name__}")


class SqlAlchemyEventStore:
    """Synchronous transactional repository; never persists credentials."""

    def __init__(self, database_url: str, *, engine: Engine | None = None) -> None:
        if not database_url and engine is None:
            raise ValueError("database_url is required")
        self.engine = engine or create_engine(database_url, pool_pre_ping=True)
        self._sessions = sessionmaker(self.engine, expire_on_commit=False)

    def initialize(self) -> None:
        """Create missing tables for local/dev use; production should use migrations."""
        Base.metadata.create_all(self.engine)

    def close(self) -> None:
        self.engine.dispose()

    def append(self, event: EventEnvelope) -> bool:
        """Append exactly once by event UUID; concurrent duplicate inserts are safe."""
        payload = _json_safe(event.payload)
        try:
            with self._sessions.begin() as session:
                session.add(StoredEvent(
                    event_id=str(event.event_id), event_type=event.event_type.value,
                    source=event.source, occurred_at=event.occurred_at,
                    received_at=event.received_at,
                    correlation_id=str(event.correlation_id) if event.correlation_id else None,
                    causation_id=str(event.causation_id) if event.causation_id else None,
                    venue=event.venue, instrument_id=event.instrument_id,
                    schema_version=event.schema_version, payload=payload,
                ))
            return True
        except IntegrityError:
            with Session(self.engine) as session:
                if session.get(StoredEvent, str(event.event_id)) is not None:
                    return False
            raise

    def upsert_order(self, record: OrderRecord) -> OrderRecord:
        """Insert or update an order by venue/client_order_id in one transaction."""
        with self._sessions.begin() as session:
            current = session.scalar(select(OrderRecord).where(
                OrderRecord.venue == record.venue,
                OrderRecord.client_order_id == record.client_order_id,
            ))
            if current is None and record.venue_order_id is not None:
                current = session.scalar(select(OrderRecord).where(
                    OrderRecord.venue == record.venue,
                    OrderRecord.venue_order_id == record.venue_order_id,
                ))
            if current is None:
                session.add(record)
                result = record
            else:
                for name in ("venue_order_id", "client_order_id", "instrument_id", "side",
                             "order_type", "status", "quantity", "filled_quantity",
                             "average_price", "updated_at"):
                    setattr(current, name, getattr(record, name))
                result = current
            session.flush()
            session.expunge(result)
            return result

    def record_fill(self, record: FillRecord) -> bool:
        """Persist a fill once per venue fill identifier; duplicates are no-ops."""
        try:
            with self._sessions.begin() as session:
                session.add(record)
                session.flush()
            return True
        except IntegrityError:
            with Session(self.engine) as session:
                existing = session.scalar(select(FillRecord.id).where(
                    FillRecord.venue == record.venue,
                    FillRecord.venue_fill_id == record.venue_fill_id,
                ))
                if existing is not None:
                    return False
            raise

    def upsert_position(self, record: PositionRecord) -> PositionRecord:
        """Replace the latest venue/account/instrument position atomically."""
        with self._sessions.begin() as session:
            current = session.scalar(select(PositionRecord).where(
                PositionRecord.venue == record.venue,
                PositionRecord.account_id == record.account_id,
                PositionRecord.instrument_id == record.instrument_id,
                PositionRecord.side == record.side,
            ))
            if current is None:
                session.add(record)
                result = record
            else:
                for name in ("market_type", "side", "quantity", "entry_price",
                             "mark_price", "leverage", "updated_at"):
                    setattr(current, name, getattr(record, name))
                result = current
            session.flush()
            session.expunge(result)
            return result

    def delete_position(
        self, *, venue: str, account_id: str, instrument_id: str, side: str
    ) -> bool:
        with self._sessions.begin() as session:
            current = session.scalar(select(PositionRecord).where(
                PositionRecord.venue == venue,
                PositionRecord.account_id == account_id,
                PositionRecord.instrument_id == instrument_id,
                PositionRecord.side == side,
            ))
            if current is None:
                return False
            session.delete(current)
            return True

    def read_after(self, *, limit: int = 500, event_type: str | None = None) -> list[StoredEvent]:
        if not 1 <= limit <= 10_000:
            raise ValueError("limit must be between 1 and 10000")
        with Session(self.engine) as session:
            query = select(StoredEvent).order_by(
                StoredEvent.occurred_at, StoredEvent.event_id
            ).limit(limit)
            if event_type:
                query = query.where(StoredEvent.event_type == event_type)
            return list(session.scalars(query))

    def find_order(
        self,
        *,
        venue: str,
        venue_order_id: str | None = None,
        client_order_id: str | None = None,
    ) -> OrderRecord | None:
        """Find one order by its venue ID or client ID without a history-page limit."""
        if not isinstance(venue, str) or not venue.strip():
            raise ValueError("venue is required")
        if (venue_order_id is None) == (client_order_id is None):
            raise ValueError("provide exactly one of venue_order_id or client_order_id")
        if venue_order_id is not None:
            if not isinstance(venue_order_id, str) or not venue_order_id.strip():
                raise ValueError("venue_order_id must be a non-empty string")
            identity_filter = OrderRecord.venue_order_id == venue_order_id
        else:
            if not isinstance(client_order_id, str) or not client_order_id.strip():
                raise ValueError("client_order_id must be a non-empty string")
            identity_filter = OrderRecord.client_order_id == client_order_id
        with Session(self.engine) as session:
            return session.scalar(select(OrderRecord).where(
                OrderRecord.venue == venue,
                identity_filter,
            ))

    def list_orders(self, *, venue: str | None = None, limit: int = 500) -> list[OrderRecord]:
        if not 1 <= limit <= 10_000:
            raise ValueError("limit must be between 1 and 10000")
        with Session(self.engine) as session:
            query = select(OrderRecord).order_by(OrderRecord.updated_at.desc()).limit(limit)
            if venue:
                query = query.where(OrderRecord.venue == venue)
            return list(session.scalars(query))

    def list_fills_for_order(self, *, venue: str, order_id: str) -> list[FillRecord]:
        """Return every persisted fill for one order, without a global history-page cap."""
        if not isinstance(venue, str) or not venue.strip():
            raise ValueError("venue is required")
        if not isinstance(order_id, str) or not order_id.strip():
            raise ValueError("order_id is required")
        with Session(self.engine) as session:
            query = select(FillRecord).where(
                FillRecord.venue == venue,
                FillRecord.order_id == order_id,
            ).order_by(FillRecord.occurred_at, FillRecord.venue_fill_id)
            return list(session.scalars(query))

    def list_fills(self, *, venue: str | None = None, limit: int = 500) -> list[FillRecord]:
        if not 1 <= limit <= 10_000:
            raise ValueError("limit must be between 1 and 10000")
        with Session(self.engine) as session:
            query = select(FillRecord).order_by(FillRecord.occurred_at.desc()).limit(limit)
            if venue:
                query = query.where(FillRecord.venue == venue)
            return list(session.scalars(query))

    def list_positions(self, *, venue: str | None = None) -> list[PositionRecord]:
        with Session(self.engine) as session:
            query = select(PositionRecord).order_by(
                PositionRecord.venue, PositionRecord.account_id, PositionRecord.instrument_id
            )
            if venue:
                query = query.where(PositionRecord.venue == venue)
            return list(session.scalars(query))
