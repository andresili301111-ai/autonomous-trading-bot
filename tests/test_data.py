from datetime import datetime, timezone

import pytest

from autotrader.data import CSVDataProvider


def test_csv_provider_loads_and_sorts_rows(tmp_path):
    source = tmp_path / "prices.csv"
    source.write_text(
        "timestamp,symbol,open,high,low,close,volume\n"
        "2026-01-02T00:00:00+00:00,ABC,2,3,1,2.5,20\n"
        "2026-01-01T00:00:00+00:00,ABC,1,2,0.5,1.5,10\n",
        encoding="utf-8",
    )
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    end = datetime(2026, 1, 3, tzinfo=timezone.utc)
    bars = CSVDataProvider(source).get_bars("ABC", start, end, "1d")
    assert len(bars) == 2
    assert bars[0].timestamp == start


def test_csv_provider_rejects_naive_timestamps(tmp_path):
    source = tmp_path / "prices.csv"
    source.write_text(
        "timestamp,symbol,open,high,low,close,volume\n"
        "2026-01-01T00:00:00,ABC,1,2,0.5,1.5,10\n",
        encoding="utf-8",
    )
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    end = datetime(2026, 1, 2, tzinfo=timezone.utc)
    with pytest.raises(ValueError, match="timezone-aware"):
        CSVDataProvider(source).get_bars("ABC", start, end, "1d")
