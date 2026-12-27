"""Strategy interfaces independent of venue and risk implementations."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Protocol

from autotrader.engine.signals import SignalProposal


class Strategy(Protocol):
    strategy_id: str
    async def generate(self, snapshot: Mapping[str, object]) -> Sequence[SignalProposal]: ...

