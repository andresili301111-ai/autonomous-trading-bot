"""Transactional SQLAlchemy store. Use SQLite for development and PostgreSQL in deployment."""
from __future__ import annotations

from sqlalchemy import create_engine, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from autotrader.engine.events import EventEnvelope
from autotrader.persistence.models import Base, StoredEvent


class SqlAlchemyEventStore:
    def __init__(self, database_url: str, *, engine: Engine | None = None) -> None:
        if not database_url and engine is None:
            raise ValueError("database_url is required")
        self.engine = engine or create_engine(database_url, pool_pre_ping=True)
        self._sessions = sessionmaker(self.engine, expire_on_commit=False)

    def initialize(self) -> None:
        Base.metadata.create_all(self.engine)

    def append(self, event: EventEnvelope) -> bool:
        """Append exactly once by event UUID; return False for a duplicate."""
        with self._sessions.begin() as session:
            if session.get(StoredEvent, str(event.event_id)) is not None:
                return False
            session.add(StoredEvent(
                event_id=str(event.event_id), event_type=event.event_type.value,
                source=event.source, occurred_at=event.occurred_at,
                received_at=event.received_at,
                correlation_id=str(event.correlation_id) if event.correlation_id else None,
                causation_id=str(event.causation_id) if event.causation_id else None,
                venue=event.venue, instrument_id=event.instrument_id,
                schema_version=event.schema_version, payload=dict(event.payload),
            ))
        return True

    def read_after(self, *, limit: int = 500, event_type: str | None = None) -> list[StoredEvent]:
        if not 1 <= limit <= 10_000:
            raise ValueError("limit must be between 1 and 10000")
        with Session(self.engine) as session:
            query = select(StoredEvent).order_by(StoredEvent.occurred_at, StoredEvent.event_id).limit(limit)
            if event_type:
                query = query.where(StoredEvent.event_type == event_type)
            return list(session.scalars(query))
