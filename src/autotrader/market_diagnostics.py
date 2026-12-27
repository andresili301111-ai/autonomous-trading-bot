"""Deterministic quality checks for normalized OHLCV series."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

from autotrader.contracts import Bar


@dataclass(frozen=True, slots=True)
class MarketDataDiagnostics:
    bar_count: int
    duplicate_timestamps: int
    out_of_order_timestamps: int
    missing_intervals: int
    zero_volume_bars: int
    warnings: tuple[str, ...]

    @property
    def healthy(self) -> bool:
        return not self.warnings


def diagnose_bars(bars: tuple[Bar, ...] | list[Bar],
                  interval: str) -> MarketDataDiagnostics:
    """Check ordering, duplicate timestamps, gaps, and zero-volume bars."""
    if not bars:
        raise ValueError("at least one bar is required for market-data diagnostics")
    units = {"m": 60, "h": 3600, "d": 86400, "w": 604800}
    try:
        amount = int(interval[:-1])
        seconds = amount * units[interval[-1]]
    except (ValueError, KeyError, IndexError) as error:
        raise ValueError("interval must look like 1m, 5m, 1h, 1d, or 1w") from error
    if amount <= 0:
        raise ValueError("interval amount must be positive")
    duplicates = out_of_order = missing = 0
    zero_volume = sum(bar.volume == 0 for bar in bars)
    seen = set()
    for index, bar in enumerate(bars):
        if bar.timestamp in seen:
            duplicates += 1
        seen.add(bar.timestamp)
        if index:
            delta = bar.timestamp - bars[index - 1].timestamp
            if delta.total_seconds() <= 0:
                out_of_order += 1
            elif delta > timedelta(seconds=seconds):
                missing += max(0, round(delta.total_seconds() / seconds) - 1)
    warnings = []
    if duplicates:
        warnings.append("duplicate timestamps detected")
    if out_of_order:
        warnings.append("timestamps are not strictly increasing")
    if missing:
        warnings.append("missing candle intervals detected")
    if zero_volume:
        warnings.append("zero-volume candles detected")
    return MarketDataDiagnostics(len(bars), duplicates, out_of_order,
                                  missing, zero_volume, tuple(warnings))
