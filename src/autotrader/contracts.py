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
        if not isinstance(self.symbol, str) or not self.symbol.strip():
            raise ValueError("symbol must be a non-empty string")
        if (
            not isinstance(self.timestamp, datetime)
            or self.timestamp.tzinfo is None
            or self.timestamp.utcoffset() is None
        ):
            raise ValueError("timestamp must be a timezone-aware datetime")
        values = (self.open, self.high, self.low, self.close, self.volume)
        if any(not isinstance(value, Decimal) for value in values):
            raise TypeError("OHLCV values must be Decimal instances")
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
        if not isinstance(self.symbol, str) or not self.symbol.strip():
            raise ValueError("symbol must be a non-empty string")
        if not isinstance(self.side, Side):
            raise TypeError("side must be a Side enum value")
        if not isinstance(self.quantity, Decimal):
            raise TypeError("quantity must be a Decimal instance")
        if not self.quantity.is_finite() or self.quantity <= 0:
            raise ValueError("quantity must be finite and positive")
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("reason must be a non-empty string")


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
