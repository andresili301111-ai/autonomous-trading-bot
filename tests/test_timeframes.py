from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from autotrader.contracts import Bar
from autotrader.timeframes import aggregate_ohlcv, timeframe_seconds


def make_bars(count=5):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return tuple(
        Bar(
            symbol="BTC/USDT",
            timestamp=start + timedelta(minutes=index),
            open=Decimal(100 + index),
            high=Decimal(102 + index),
            low=Decimal(99 + index),
            close=Decimal(101 + index),
            volume=Decimal(2),
        )
        for index in range(count)
    )


def test_timeframe_seconds_parses_fixed_utc_intervals():
    assert timeframe_seconds("15s") == 15
    assert timeframe_seconds("5m") == 300
    assert timeframe_seconds("2h") == 7200
    assert timeframe_seconds("1d") == 86400


@pytest.mark.parametrize("value", ["0m", "-1m", "1w", "1M", "1.5h", "", " 1h"])
def test_timeframe_seconds_rejects_unsupported_intervals(value):
    with pytest.raises(ValueError):
        timeframe_seconds(value)


def test_aggregate_complete_five_minute_bar():
    result = aggregate_ohlcv(
        make_bars(), source_timeframe="1m", target_timeframe="5m"
    )
    assert len(result) == 1
    bar = result[0]
    assert bar.timestamp == datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert bar.open == Decimal(100)
    assert bar.high == Decimal(106)
    assert bar.low == Decimal(99)
    assert bar.close == Decimal(105)
    assert bar.volume == Decimal(10)


def test_full_source_count_is_not_enough_until_target_bucket_closes():
    bars = make_bars()
    start = bars[0].timestamp
    still_forming = aggregate_ohlcv(
        bars,
        source_timeframe="1m",
        target_timeframe="5m",
        as_of=start + timedelta(minutes=4, seconds=59),
    )
    closed = aggregate_ohlcv(
        bars,
        source_timeframe="1m",
        target_timeframe="5m",
        as_of=start + timedelta(minutes=5),
    )
    assert still_forming == ()
    assert len(closed) == 1


def test_include_partial_explicitly_allows_current_bucket():
    bars = make_bars()
    result = aggregate_ohlcv(
        bars,
        source_timeframe="1m",
        target_timeframe="5m",
        include_partial=True,
        as_of=bars[0].timestamp + timedelta(minutes=4, seconds=30),
    )
    assert len(result) == 1
    assert result[0].volume == Decimal(10)


def test_as_of_must_be_timezone_aware():
    with pytest.raises(ValueError, match="timezone-aware"):
        aggregate_ohlcv(
            make_bars(),
            source_timeframe="1m",
            target_timeframe="5m",
            as_of=datetime(2026, 1, 1),
        )


def test_incomplete_bucket_is_omitted_by_default_and_opt_in_partial():
    bars = make_bars(4)
    assert aggregate_ohlcv(
        bars, source_timeframe="1m", target_timeframe="5m"
    ) == ()
    partial = aggregate_ohlcv(
        bars, source_timeframe="1m", target_timeframe="5m", include_partial=True
    )
    assert len(partial) == 1
    assert partial[0].volume == Decimal(8)


def test_missing_source_bar_drops_entire_bucket_by_default():
    bars = make_bars()
    result = aggregate_ohlcv(
        (bars[0], bars[1], bars[3], bars[4]),
        source_timeframe="1m",
        target_timeframe="5m",
    )
    assert result == ()


def test_multiple_complete_buckets_are_aggregated_independently():
    bars = make_bars(10)
    result = aggregate_ohlcv(
        bars, source_timeframe="1m", target_timeframe="5m"
    )
    assert len(result) == 2
    assert result[0].close == Decimal(105)
    assert result[1].open == Decimal(105)
    assert result[1].close == Decimal(110)


def test_target_must_be_an_integer_multiple_of_source():
    with pytest.raises(ValueError, match="integer multiple"):
        aggregate_ohlcv(
            make_bars(), source_timeframe="2m", target_timeframe="5m"
        )


def test_unsorted_or_duplicate_bars_are_rejected():
    bars = make_bars()
    with pytest.raises(ValueError, match="strictly increasing"):
        aggregate_ohlcv(
            (bars[1], bars[0]), source_timeframe="1m", target_timeframe="5m"
        )
    with pytest.raises(ValueError, match="strictly increasing"):
        aggregate_ohlcv(
            (bars[0], bars[0]), source_timeframe="1m", target_timeframe="5m"
        )


def test_mixed_symbols_are_rejected():
    first = make_bars(1)[0]
    other = Bar(
        symbol="ETH/USDT",
        timestamp=first.timestamp + timedelta(minutes=1),
        open=Decimal(1), high=Decimal(2), low=Decimal(1),
        close=Decimal(2), volume=Decimal(1),
    )
    with pytest.raises(ValueError, match="same instrument"):
        aggregate_ohlcv(
            (first, other), source_timeframe="1m", target_timeframe="2m"
        )


def test_unaligned_timestamp_is_rejected():
    bar = make_bars(1)[0]
    unaligned = Bar(
        symbol=bar.symbol,
        timestamp=bar.timestamp + timedelta(seconds=1),
        open=bar.open, high=bar.high, low=bar.low,
        close=bar.close, volume=bar.volume,
    )
    with pytest.raises(ValueError, match="aligned"):
        aggregate_ohlcv(
            (unaligned,), source_timeframe="1m", target_timeframe="5m"
        )
