"""Engine-neutral domain objects shared by data, strategies, and simulations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from enum import StrEnum


class DomainValidationError(ValueError):
    """Raised when market data violates the canonical domain contract."""


class BarInterval(StrEnum):
    MINUTE_1 = "1m"
    MINUTE_5 = "5m"
    MINUTE_15 = "15m"
    HOUR_1 = "1h"
    DAY_1 = "1d"


@dataclass(frozen=True, slots=True)
class InstrumentId:
    """Stable instrument identity, e.g. BTC-USD on a named venue."""

    symbol: str
    venue: str

    def __post_init__(self) -> None:
        if not self.symbol.strip():
            raise DomainValidationError("symbol must not be empty")
        if not self.venue.strip():
            raise DomainValidationError("venue must not be empty")


@dataclass(frozen=True, slots=True)
class OHLCVBar:
    """A completed OHLCV bar with UTC timestamp and decimal values."""

    instrument: InstrumentId
    interval: BarInterval
    timestamp: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal

    def __post_init__(self) -> None:
        if self.timestamp.tzinfo is None or self.timestamp.utcoffset() is None:
            raise DomainValidationError("timestamp must be timezone-aware")
        object.__setattr__(self, "timestamp", self.timestamp.astimezone(timezone.utc))

        values = {
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "volume": self.volume,
        }
        for name, value in values.items():
            if not isinstance(value, Decimal):
                raise DomainValidationError(f"{name} must be Decimal")
            if not value.is_finite():
                raise DomainValidationError(f"{name} must be finite")

        if min(self.open, self.high, self.low, self.close) <= 0:
            raise DomainValidationError("OHLC prices must be positive")
        if self.volume < 0:
            raise DomainValidationError("volume must not be negative")
        if self.high < max(self.open, self.close, self.low):
            raise DomainValidationError("high must be >= open, close, and low")
        if self.low > min(self.open, self.close, self.high):
            raise DomainValidationError("low must be <= open, close, and high")
