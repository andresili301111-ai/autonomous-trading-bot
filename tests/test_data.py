from datetime import timezone
from decimal import Decimal

import pytest

from trading_bot.data import CsvOHLCVDataSource
from trading_bot.domain import BarInterval, DomainValidationError, InstrumentId


def test_csv_source_loads_and_sorts_bars(tmp_path):
    path = tmp_path / "bars.csv"
    path.write_text(
        "timestamp,open,high,low,close,volume\n"
        "2026-01-01T00:01:00Z,11,12,10,11.5,2\n"
        "2026-01-01T00:00:00Z,10,11,9,10.5,1\n",
        encoding="utf-8",
    )
    source = CsvOHLCVDataSource(
        path, InstrumentId("BTC-USD", "SIM"), BarInterval.MINUTE_1
    )
    bars = source.load_bars()
    assert len(bars) == 2
    assert bars[0].timestamp.tzinfo == timezone.utc
    assert bars[0].close == Decimal("10.5")


def test_csv_source_rejects_missing_columns(tmp_path):
    path = tmp_path / "bad.csv"
    path.write_text("timestamp,close\n2026-01-01T00:00:00Z,10\n", encoding="utf-8")
    source = CsvOHLCVDataSource(
        path, InstrumentId("BTC-USD", "SIM"), BarInterval.MINUTE_1
    )
    with pytest.raises(DomainValidationError, match="missing required columns"):
        source.load_bars()
