from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from trading_bot.domain import BarInterval, InstrumentId, OHLCVBar
from trading_bot.simulation import BacktestConfig, BacktestEngine
from trading_bot.strategy import SMACrossoverStrategy


def make_bars(opens, closes):
    instrument = InstrumentId("BTC-USD", "SIM")
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    bars = []
    for index, (open_price, close_price) in enumerate(zip(opens, closes)):
        high = max(open_price, close_price)
        low = min(open_price, close_price)
        bars.append(
            OHLCVBar(
                instrument=instrument,
                interval=BarInterval.MINUTE_1,
                timestamp=start + timedelta(minutes=index),
                open=Decimal(str(open_price)),
                high=Decimal(str(high)),
                low=Decimal(str(low)),
                close=Decimal(str(close_price)),
                volume=Decimal("10"),
            )
        )
    return bars


def test_strategy_signal_is_filled_on_following_bar_open():
    bars = make_bars([10, 20, 30], [10, 20, 40])
    strategy = SMACrossoverStrategy(fast_period=1, slow_period=2)
    result = BacktestEngine(
        BacktestConfig(
            initial_cash=Decimal("100"),
            fee_rate=Decimal("0"),
            slippage_rate=Decimal("0"),
        )
    ).run(bars, strategy)

    assert result.trade_count == 1
    assert result.equity_curve[1].units == Decimal("0")
    assert result.equity_curve[2].units > Decimal("0")
    assert result.final_equity > Decimal("133.3")
    assert result.final_equity < Decimal("133.4")


def test_fees_reduce_final_equity():
    bars = make_bars([10, 20, 30], [10, 20, 40])
    strategy = SMACrossoverStrategy(fast_period=1, slow_period=2)
    no_fee = BacktestEngine(
        BacktestConfig(Decimal("100"), Decimal("0"), Decimal("0"))
    ).run(bars, strategy)
    with_fee = BacktestEngine(
        BacktestConfig(Decimal("100"), Decimal("0.01"), Decimal("0"))
    ).run(bars, strategy)
    assert with_fee.final_equity < no_fee.final_equity
    assert all(point.cash >= 0 for point in with_fee.equity_curve)


def test_backtest_rejects_unsorted_bars():
    bars = make_bars([10, 20, 30], [10, 20, 30])
    bars[1], bars[2] = bars[2], bars[1]
    with pytest.raises(ValueError, match="strictly ordered"):
        BacktestEngine().run(bars, SMACrossoverStrategy(1, 2))


def test_config_rejects_invalid_cost_rates():
    with pytest.raises(ValueError):
        BacktestConfig(fee_rate=Decimal("1"))
