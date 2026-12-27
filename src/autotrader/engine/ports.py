"""Ports separating orchestration from exchange, strategy and storage adapters."""
from __future__ import annotations

from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Protocol, runtime_checkable

from autotrader.engine.events import EventEnvelope
from autotrader.engine.signals import AccountMode, ExecutionAuthorization, SignalProposal


@runtime_checkable
class MarketDataPort(Protocol):
    async def stream(self, instruments: Sequence[str]) -> AsyncIterator[EventEnvelope]: ...


@runtime_checkable
class StrategyPort(Protocol):
    async def propose(self, market_snapshot: Mapping[str, object]) -> Sequence[SignalProposal]: ...


@runtime_checkable
class ModelPort(Protocol):
    async def infer(self, features: Mapping[str, float]) -> Mapping[str, object]: ...


@runtime_checkable
class DemoExecutionPort(Protocol):
    account_mode: AccountMode
    async def submit(self, authorization: ExecutionAuthorization) -> str: ...
    async def reconcile(self) -> Mapping[str, object]: ...


@runtime_checkable
class EventStorePort(Protocol):
    """Synchronous contract matching the SQLAlchemy store's transaction boundary."""
    def append(self, event: EventEnvelope) -> bool: ...
