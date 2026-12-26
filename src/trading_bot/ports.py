"""Ports that keep the domain independent from data vendors and trading engines."""

from __future__ import annotations

from decimal import Decimal
from typing import Protocol, Sequence

from trading_bot.domain import OHLCVBar


class HistoricalDataSource(Protocol):
    """Loads normalized historical bars for one instrument and interval."""

    def load_bars(self) -> Sequence[OHLCVBar]:
        """Return bars ordered by timestamp, oldest first."""


class Strategy(Protocol):
    """Pure strategy contract; implementations must not perform I/O."""

    def target_weight(self, history: Sequence[OHLCVBar]) -> Decimal:
        """Return desired portfolio weight in the range [0, 1]."""


class EngineAdapter(Protocol):
    """Boundary for an optional external simulation engine adapter."""

    @property
    def engine_name(self) -> str:
        """Human-readable engine identifier."""
