from datetime import datetime, timezone
from decimal import Decimal

import pytest

from autotrader.backtest import BacktestEngine
from autotrader.contracts import Bar


class NoopStrategy:
    def on_bar(self, bar):
        return ()


def test_backtest_rejects_zero_open_or_close_prices():
    candle = Bar(
        symbol="TEST",
        timestamp=datetime(2026, 1, 1, tzinfo=timezone.utc),
        open=Decimal(0),
        high=Decimal(1),
        low=Decimal(0),
        close=Decimal(1),
        volume=Decimal(100),
    )
    with pytest.raises(ValueError, match="positive"):
        BacktestEngine().run(NoopStrategy(), [candle])
