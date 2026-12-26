from decimal import Decimal

from autotrader.backtest import BacktestConfig, BacktestEngine
from autotrader.contracts import OrderIntent, Side

from test_backtest import bar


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
    candles = [bar(0, 10, 10), bar(1, 10, 10), bar(2, 10, 10)]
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
