"""Engine-neutral contracts shared by research and execution adapters.

These contracts intentionally do not submit real orders. Live execution remains
out of scope until venue permissions, credentials, and compliance are reviewed.
"""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Protocol


class Side(str, Enum):
    BUY = "buy"
    SELL = "sell"


@dataclass(frozen=True, slots=True)
class Bar:
    """A normalized OHLCV bar. Timestamps must be timezone-aware."""

    symbol: str
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal

    def __post_init__(self) -> None:
        if not self.symbol.strip():
            raise ValueError("symbol must not be empty")
        if self.timestamp.tzinfo is None or self.timestamp.utcoffset() is None:
            raise ValueError("timestamp must be timezone-aware")
        values = (self.open, self.high, self.low, self.close, self.volume)
        if any(not value.is_finite() for value in values):
            raise ValueError("OHLCV values must be finite")
        if min(self.open, self.high, self.low, self.close, self.volume) < 0:
            raise ValueError("OHLCV values must be non-negative")
        if self.high < max(self.open, self.close, self.low):
            raise ValueError("high must be >= open, close, and low")
        if self.low > min(self.open, self.close, self.high):
            raise ValueError("low must be <= open, close, and high")


@dataclass(frozen=True, slots=True)
class OrderIntent:
    """A strategy's proposed action; not a broker order."""

    symbol: str
    side: Side
    quantity: Decimal
    reason: str

    def __post_init__(self) -> None:
        if not self.symbol.strip():
            raise ValueError("symbol must not be empty")
        if not isinstance(self.side, Side):
            raise ValueError("side must be a Side enum value")
        if not self.quantity.is_finite() or self.quantity <= 0:
            raise ValueError("quantity must be finite and positive")
        if not self.reason.strip():
            raise ValueError("reason must not be empty")


class Strategy(Protocol):
    def on_bar(self, bar: Bar) -> Sequence[OrderIntent]:
        """Return proposed intents for a bar; never route them to a broker."""


class HistoricalDataProvider(Protocol):
    def get_bars(
        self, symbol: str, start: datetime, end: datetime, interval: str
    ) -> Sequence[Bar]:
        """Return normalized historical bars for the requested period."""


class BacktestEngine(Protocol):
    def run(self, strategy: Strategy, bars: Sequence[Bar]) -> object:
        """Run a deterministic simulation and return engine-specific results."""
