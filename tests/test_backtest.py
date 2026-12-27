from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from autotrader.backtest import BacktestConfig, BacktestEngine
from autotrader.contracts import Bar, OrderIntent, Side
from autotrader.strategies import MovingAverageCross


def bar(day, open_price, close_price):
    open_value = Decimal(str(open_price))
    close_value = Decimal(str(close_price))
    return Bar(
        symbol="TEST",
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(days=day),
        open=open_value,
        high=max(open_value, close_value) + Decimal(1),
        low=min(open_value, close_value) - Decimal(1),
        close=close_value,
        volume=Decimal(1000),
    )


class BuyThenSell:
    def __init__(self):
        self.count = 0

    def on_bar(self, candle):
        self.count += 1
        if self.count == 1:
            return (OrderIntent("TEST", Side.BUY, Decimal(2), "test entry"),)
        if self.count == 3:
            return (OrderIntent("TEST", Side.SELL, Decimal(2), "test exit"),)
        return ()


def test_orders_fill_on_next_bar_open_and_charge_costs():
    candles = [bar(0, 10, 10), bar(1, 11, 12), bar(2, 13, 13), bar(3, 14, 15)]
    result = BacktestEngine(
        BacktestConfig(initial_cash=Decimal(1000), fee_rate=Decimal("0.01"), slippage_rate=Decimal(0))
    ).run(BuyThenSell(), candles)

    assert len(result.fills) == 2
    assert result.fills[0].timestamp == candles[1].timestamp
    assert result.fills[0].price == Decimal(11)
    assert result.fills[1].timestamp == candles[3].timestamp
    assert result.metrics.closed_trades == 1
    assert result.metrics.final_equity == Decimal(1000) + result.metrics.net_profit
    assert result.metrics.net_profit == Decimal("5.50")


def test_engine_rejects_unsorted_bars():
    candles = [bar(1, 10, 10), bar(0, 10, 10)]
    with pytest.raises(ValueError, match="strictly increasing"):
        BacktestEngine().run(BuyThenSell(), candles)


def test_engine_rejects_multiple_symbols():
    first = bar(0, 10, 10)
    second = Bar(
        symbol="OTHER", timestamp=first.timestamp + timedelta(days=1),
        open=Decimal(10), high=Decimal(11), low=Decimal(9),
        close=Decimal(10), volume=Decimal(1),
    )
    with pytest.raises(ValueError, match="one symbol"):
        BacktestEngine().run(BuyThenSell(), [first, second])


def test_sma_strategy_waits_for_warmup():
    strategy = MovingAverageCross("TEST", fast_period=2, slow_period=3)
    assert strategy.on_bar(bar(0, 10, 10)) == ()
    assert strategy.on_bar(bar(1, 11, 11)) == ()



def test_engine_rejects_sell_intent_larger_than_available_position():
    class BuyThenOversell:
        def __init__(self):
            self.count = 0

        def on_bar(self, candle):
            self.count += 1
            if self.count == 1:
                return (OrderIntent("TEST", Side.BUY, Decimal(1), "entry"),)
            if self.count == 2:
                return (OrderIntent("TEST", Side.SELL, Decimal(2), "invalid oversell"),)
            return ()

    with pytest.raises(ValueError, match="exceeds available long position"):
        BacktestEngine(
            BacktestConfig(
                initial_cash=Decimal(100),
                fee_rate=Decimal(0),
                slippage_rate=Decimal(0),
            )
        ).run(BuyThenOversell(), [bar(0, 10, 10), bar(1, 10, 10), bar(2, 10, 10)])


@pytest.mark.parametrize(
    "changes",
    [
        {"initial_cash": 1000.0},
        {"fee_rate": 0.001},
        {"slippage_rate": True},
        {"max_participation_rate": 0.1},
    ],
)
def test_backtest_config_rejects_untyped_numeric_values(changes):
    values = {
        "initial_cash": Decimal(1000),
        "fee_rate": Decimal("0.001"),
        "slippage_rate": Decimal("0.0005"),
    }
    values.update(changes)
    with pytest.raises(TypeError):
        BacktestConfig(**values)
