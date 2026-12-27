from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from autotrader.contracts import Bar
from autotrader.market_diagnostics import diagnose_bars


def bar(minute: int, volume: str = "10") -> Bar:
    return Bar(
        symbol="BTC/USDT",
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=minute),
        open=Decimal(100), high=Decimal(101), low=Decimal(99),
        close=Decimal(100), volume=Decimal(volume),
    )


def test_diagnostics_detect_gaps_and_zero_volume():
    result = diagnose_bars([bar(0), bar(1, "0"), bar(4)], "1m")
    assert result.missing_intervals == 2
    assert result.zero_volume_bars == 1
    assert not result.healthy


def test_diagnostics_clean_series_is_healthy():
    result = diagnose_bars([bar(0), bar(1), bar(2)], "1m")
    assert result.healthy
    assert result.bar_count == 3


def test_invalid_interval_is_rejected():
    with pytest.raises(ValueError):
        diagnose_bars([bar(0)], "minute")



def test_empty_series_is_not_reported_as_healthy():
    with pytest.raises(ValueError, match="at least one bar"):
        diagnose_bars([], "1m")
