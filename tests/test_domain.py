from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from trading_bot.domain import (
    BarInterval,
    DomainValidationError,
    InstrumentId,
    OHLCVBar,
)


def make_bar(**overrides):
    values = {
        "instrument": InstrumentId("BTC-USD", "SIM"),
        "interval": BarInterval.MINUTE_1,
        "timestamp": datetime(2026, 1, 1, tzinfo=timezone.utc),
        "open": Decimal("100"),
        "high": Decimal("110"),
        "low": Decimal("90"),
        "close": Decimal("105"),
        "volume": Decimal("2.5"),
    }
    values.update(overrides)
    return OHLCVBar(**values)


def test_bar_accepts_valid_ohlcv():
    bar = make_bar()
    assert bar.close == Decimal("105")
    assert bar.volume == Decimal("2.5")


def test_bar_normalizes_timestamp_to_utc():
    timestamp = datetime(2026, 1, 1, 3, tzinfo=timezone(timedelta(hours=3)))
    assert make_bar(timestamp=timestamp).timestamp == datetime(
        2026, 1, 1, tzinfo=timezone.utc
    )


def test_bar_rejects_naive_timestamp():
    with pytest.raises(DomainValidationError, match="timezone-aware"):
        make_bar(timestamp=datetime(2026, 1, 1))


@pytest.mark.parametrize("field", ["open", "high", "low", "close"])
def test_bar_rejects_non_positive_price(field):
    with pytest.raises(DomainValidationError, match="positive"):
        make_bar(**{field: Decimal("0")})


def test_bar_rejects_negative_volume():
    with pytest.raises(DomainValidationError, match="volume"):
        make_bar(volume=Decimal("-1"))


def test_bar_rejects_inconsistent_high():
    with pytest.raises(DomainValidationError, match="high"):
        make_bar(high=Decimal("101"))


def test_bar_rejects_inconsistent_low():
    with pytest.raises(DomainValidationError, match="low"):
        make_bar(low=Decimal("101"))


def test_bar_rejects_float_values():
    with pytest.raises(DomainValidationError, match="Decimal"):
        make_bar(close=105.0)
