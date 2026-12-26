from datetime import datetime, timedelta, timezone
from decimal import Decimal

from autotrader.backtest import BacktestConfig, BacktestEngine
from autotrader.contracts import Bar, OrderIntent, Side


def make_bar(day):
    price = Decimal("10")
    return Bar(
        symbol="TEST",
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(days=day),
        open=price,
        high=Decimal("11"),
        low=Decimal("9"),
        close=price,
        volume=Decimal("1000"),
    )


class BuyThenBreakevenSell:
    def __init__(self):
        self.count = 0

    def on_bar(self, candle):
        self.count += 1
        if self.count == 1:
            return (OrderIntent("TEST", Side.BUY, Decimal("1"), "entry"),)
        if self.count == 2:
            return (OrderIntent("TEST", Side.SELL, Decimal("1"), "exit"),)
        return ()


def test_breakeven_trade_is_reported_separately():
    candles = [make_bar(0), make_bar(1), make_bar(2)]
    result = BacktestEngine(
        BacktestConfig(
            initial_cash=Decimal("100"),
            fee_rate=Decimal("0"),
            slippage_rate=Decimal("0"),
        )
    ).run(BuyThenBreakevenSell(), candles)

    assert result.metrics.closed_trades == 1
    assert result.metrics.breakeven_trades == 1
    assert result.metrics.winning_trades == 0
    assert result.metrics.losing_trades == 0
    assert result.metrics.win_rate == Decimal("0")
    assert result.metrics.profit_factor is None


class BuyTwoThenPartiallySell:
    def __init__(self):
        self.count = 0

    def on_bar(self, candle):
        self.count += 1
        if self.count == 1:
            return (OrderIntent("TEST", Side.BUY, Decimal("2"), "entry"),)
        if self.count == 2:
            return (OrderIntent("TEST", Side.SELL, Decimal("1"), "partial exit"),)
        return ()


def test_partial_close_keeps_remaining_position_open():
    result = BacktestEngine(
        BacktestConfig(
            initial_cash=Decimal("100"),
            fee_rate=Decimal("0"),
            slippage_rate=Decimal("0"),
        )
    ).run(BuyTwoThenPartiallySell(), [make_bar(0), make_bar(1), make_bar(2)])

    assert len(result.closed_trades) == 1
    assert result.closed_trades[0].quantity == Decimal("1")
    assert result.equity_curve[-1].position_quantity == Decimal("1")
