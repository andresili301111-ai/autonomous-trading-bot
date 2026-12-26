from datetime import datetime, timedelta, timezone
from decimal import Decimal

from autotrader.backtest import BacktestConfig, BacktestEngine
from autotrader.contracts import Bar, OrderIntent, Side


def make_bar(day):
    return Bar(
        symbol="TEST",
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(days=day),
        open=Decimal(10),
        high=Decimal(11),
        low=Decimal(9),
        close=Decimal(10),
        volume=Decimal(10),
    )


class BuyTwoOnce:
    def __init__(self):
        self.emitted = False

    def on_bar(self, bar):
        if not self.emitted:
            self.emitted = True
            return (OrderIntent("TEST", Side.BUY, Decimal(2), "buy"),)
        return ()


def test_cash_limited_remainder_is_not_carried_as_a_live_order():
    result = BacktestEngine(
        BacktestConfig(
            initial_cash=Decimal(10),
            fee_rate=Decimal(0),
            slippage_rate=Decimal(0),
        )
    ).run(BuyTwoOnce(), [make_bar(0), make_bar(1), make_bar(2)])

    assert len(result.fills) == 1
    assert result.fills[0].quantity == Decimal(1)
    assert result.pending_orders == ()


class BuyOnFinalBar:
    def on_bar(self, bar):
        return (OrderIntent("TEST", Side.BUY, Decimal(1), "last-bar signal"),)


def test_unfilled_last_bar_signal_is_exposed_as_pending():
    result = BacktestEngine().run(BuyOnFinalBar(), [make_bar(0)])
    assert result.fills == ()
    assert len(result.pending_orders) == 1
    assert result.pending_orders[0].quantity == Decimal(1)
