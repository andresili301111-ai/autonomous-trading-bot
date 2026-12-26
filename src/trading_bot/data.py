"""Historical market-data loading and normalization."""

from __future__ import annotations

import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from trading_bot.domain import BarInterval, DomainValidationError, InstrumentId, OHLCVBar


class CsvOHLCVDataSource:
    """Read a normalized OHLCV CSV without introducing a vendor dependency.

    Required columns: timestamp, open, high, low, close, volume.
    Timestamps must be ISO-8601 and timezone-aware.
    """

    REQUIRED_COLUMNS = ("timestamp", "open", "high", "low", "close", "volume")

    def __init__(
        self,
        path: str | Path,
        instrument: InstrumentId,
        interval: BarInterval,
    ) -> None:
        self.path = Path(path)
        self.instrument = instrument
        self.interval = interval

    def load_bars(self) -> list[OHLCVBar]:
        if not self.path.is_file():
            raise FileNotFoundError(self.path)

        bars: list[OHLCVBar] = []
        with self.path.open("r", encoding="utf-8", newline="") as file:
            reader = csv.DictReader(file)
            columns = set(reader.fieldnames or ())
            missing = set(self.REQUIRED_COLUMNS) - columns
            if missing:
                raise DomainValidationError(
                    f"CSV is missing required columns: {', '.join(sorted(missing))}"
                )

            for line_number, row in enumerate(reader, start=2):
                try:
                    timestamp = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00"))
                    values = {
                        name: Decimal(row[name])
                        for name in ("open", "high", "low", "close", "volume")
                    }
                    bar = OHLCVBar(
                        instrument=self.instrument,
                        interval=self.interval,
                        timestamp=timestamp,
                        **values,
                    )
                except (ValueError, InvalidOperation, TypeError) as exc:
                    raise DomainValidationError(
                        f"Invalid OHLCV data at CSV line {line_number}: {exc}"
                    ) from exc
                bars.append(bar)

        bars.sort(key=lambda item: item.timestamp)
        timestamps = [bar.timestamp for bar in bars]
        if len(timestamps) != len(set(timestamps)):
            raise DomainValidationError("CSV contains duplicate bar timestamps")
        return bars
