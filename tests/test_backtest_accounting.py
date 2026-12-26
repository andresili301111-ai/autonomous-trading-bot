from datetime import datetime, timedelta, timezone
from decimal import Decimal

from autotrader.backtest import BacktestConfig, BacktestEngine
from autotrader.contracts import Bar, OrderIntent, Side


def make_bar(day, open_price="10", volume="10"):
    open_value = Decimal(open_price)
    return Bar(
        symbol="TEST",
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(days=day),
        open=open_value,
        high=max(open_value, Decimal(11)),
        low=Decimal(7),
        close=open_value,
        volume=Decimal(volume),
    )


class BuyThenBreakevenSell:
    def __init__(self):
        self.count = 0

    def on_bar(self, candle):
        self.count += 1
        if self.count == 1:
            return (OrderIntent("TEST", Side.BUY, Decimal(1), "entry"),)
        if self.count == 2:
            return (OrderIntent("TEST", Side.SELL, Decimal(1), "exit"),)
        return ()


def test_breakeven_trade_is_reported_separately():
    candles = [make_bar(0), make_bar(1), make_bar(2)]
    result = BacktestEngine(
        BacktestConfig(
            initial_cash=Decimal(100),
            fee_rate=Decimal(0),
            slippage_rate=Decimal(0),
        )
    ).run(BuyThenBreakevenSell(), candles)

    assert result.metrics.closed_trades == 1
    assert result.metrics.breakeven_trades == 1
    assert result.metrics.winning_trades == 0
    assert result.metrics.losing_trades == 0
    assert result.metrics.win_rate == Decimal(0)
    assert result.metrics.profit_factor is None


class BuyTwoThenPartiallySell:
    def __init__(self):
        self.count = 0

    def on_bar(self, candle):
        self.count += 1
        if self.count == 1:
            return (OrderIntent("TEST", Side.BUY, Decimal(2), "entry"),)
        if self.count == 2:
            return (OrderIntent("TEST", Side.SELL, Decimal(1), "partial exit"),)
        return ()


def test_partial_close_keeps_remaining_position_open():
    result = BacktestEngine(
        BacktestConfig(
            initial_cash=Decimal(100),
            fee_rate=Decimal(0),
            slippage_rate=Decimal(0),
        )
    ).run(BuyTwoThenPartiallySell(), [make_bar(0), make_bar(1), make_bar(2)])

    assert len(result.closed_trades) == 1
    assert result.closed_trades[0].quantity == Decimal(1)
    assert result.equity_curve[-1].position_quantity == Decimal(1)


class WinThenLoss:
    def __init__(self):
        self.count = 0

    def on_bar(self, candle):
        self.count += 1
        if self.count in (1, 3):
            return (OrderIntent("TEST", Side.BUY, Decimal(1), "entry"),)
        if self.count in (2, 4):
            return (OrderIntent("TEST", Side.SELL, Decimal(1), "exit"),)
        return ()


def test_trade_expectancy_and_payoff_statistics():
    candles = [
        make_bar(0, "10"),
        make_bar(1, "10"),
        make_bar(2, "12"),
        make_bar(3, "10"),
        make_bar(4, "8"),
    ]
    result = BacktestEngine(
        BacktestConfig(
            initial_cash=Decimal(100),
            fee_rate=Decimal(0),
            slippage_rate=Decimal(0),
        )
    ).run(WinThenLoss(), candles)

    assert result.metrics.winning_trades == 1
    assert result.metrics.losing_trades == 1
    assert result.metrics.average_win == Decimal(2)
    assert result.metrics.average_loss == Decimal(2)
    assert result.metrics.expectancy == Decimal(0)
    assert result.metrics.break_even_win_rate == Decimal("0.5")
    assert result.metrics.payoff_ratio == Decimal(1)
    assert result.metrics.profit_factor == Decimal(1)
