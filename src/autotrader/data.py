"""CSV historical OHLCV ingestion with strict timestamp and numeric validation."""
from __future__ import annotations

import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from autotrader.contracts import Bar


class CSVDataProvider:
    """Load a CSV with columns: timestamp,symbol,open,high,low,close,volume."""

    REQUIRED_COLUMNS = {
        "timestamp", "symbol", "open", "high", "low", "close", "volume"
    }

    def get_bars(
        self,
        symbol: str,
        start: datetime | None = None,
        end: datetime | None = None,
        interval: str | None = None,
        *,
        path: str | Path,
    ) -> tuple[Bar, ...]:
        del interval  # CSV rows already represent the caller's chosen interval.
        if start is not None and (start.tzinfo is None or start.utcoffset() is None):
            raise ValueError("start must be timezone-aware")
        if end is not None and (end.tzinfo is None or end.utcoffset() is None):
            raise ValueError("end must be timezone-aware")
        if start is not None and end is not None and start >= end:
            raise ValueError("start must be earlier than end")

        bars: list[Bar] = []
        with Path(path).open("r", encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            columns = set(reader.fieldnames or ())
            missing = self.REQUIRED_COLUMNS - columns
            if missing:
                raise ValueError(f"CSV is missing columns: {', '.join(sorted(missing))}")

            for line_number, row in enumerate(reader, start=2):
                if row["symbol"].strip() != symbol:
                    continue
                try:
                    timestamp = datetime.fromisoformat(row["timestamp"].strip().replace("Z", "+00:00"))
                    values = {
                        name: Decimal(row[name].strip())
                        for name in ("open", "high", "low", "close", "volume")
                    }
                    bar = Bar(symbol=symbol, timestamp=timestamp, **values)
                except (ValueError, InvalidOperation) as error:
                    raise ValueError(f"invalid OHLCV row at line {line_number}: {error}") from error
                if start is not None and bar.timestamp < start:
                    continue
                if end is not None and bar.timestamp >= end:
                    continue
                bars.append(bar)

        bars.sort(key=lambda item: item.timestamp)
        if not bars:
            raise ValueError(f"no rows found for symbol {symbol!r} in the requested range")
        return tuple(bars)
