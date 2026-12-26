from datetime import datetime, timedelta, timezone
from decimal import Decimal

from autotrader.backtest import BacktestConfig, BacktestEngine
from autotrader.contracts import Bar, OrderIntent, Side


def make_bar(day, volume="10"):
    price = Decimal(10)
    return Bar(
        symbol="TEST",
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(days=day),
        open=price,
        high=Decimal(11),
        low=Decimal(9),
        close=price,
        volume=Decimal(volume),
    )


class BuyTwoOnce:
    def __init__(self):
        self.emitted = False

    def on_bar(self, candle):
        if not self.emitted:
            self.emitted = True
            return (OrderIntent("TEST", Side.BUY, Decimal(2), "limited-liquidity entry"),)
        return ()


def test_volume_participation_creates_deterministic_partial_fills():
    result = BacktestEngine(
        BacktestConfig(
            initial_cash=Decimal(1000),
            fee_rate=Decimal(0),
            slippage_rate=Decimal(0),
            max_participation_rate=Decimal("0.1"),
        )
    ).run(BuyTwoOnce(), [make_bar(0), make_bar(1), make_bar(2)])

    assert len(result.fills) == 2
    assert [fill.quantity for fill in result.fills] == [Decimal(1), Decimal(1)]
    assert result.equity_curve[-1].position_quantity == Decimal(2)
    assert result.pending_orders == ()
