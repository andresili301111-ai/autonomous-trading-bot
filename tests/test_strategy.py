from datetime import datetime, timedelta, timezone
from decimal import Decimal

from trading_bot.domain import BarInterval, InstrumentId, OHLCVBar
from trading_bot.strategy import SMACrossoverStrategy


def make_bars(closes):
    instrument = InstrumentId("BTC-USD", "SIM")
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return [
        OHLCVBar(
            instrument=instrument,
            interval=BarInterval.MINUTE_1,
            timestamp=start + timedelta(minutes=index),
            open=Decimal(str(price)),
            high=Decimal(str(price)),
            low=Decimal(str(price)),
            close=Decimal(str(price)),
            volume=Decimal("1"),
        )
        for index, price in enumerate(closes)
    ]


def test_sma_strategy_stays_flat_during_warmup():
    strategy = SMACrossoverStrategy(fast_period=1, slow_period=3)
    assert strategy.target_weight(make_bars([10, 11])) == Decimal("0")


def test_sma_strategy_enters_long_when_fast_average_is_above_slow():
    strategy = SMACrossoverStrategy(fast_period=1, slow_period=3)
    assert strategy.target_weight(make_bars([10, 10, 12])) == Decimal("1")


def test_sma_strategy_exits_when_fast_average_is_not_above_slow():
    strategy = SMACrossoverStrategy(fast_period=1, slow_period=3)
    assert strategy.target_weight(make_bars([10, 12, 9])) == Decimal("0")
