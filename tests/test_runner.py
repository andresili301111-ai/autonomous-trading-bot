from datetime import datetime, timedelta, timezone
from decimal import Decimal

from trading_bot.data import CsvOHLCVDataSource
from trading_bot.domain import BarInterval, InstrumentId
from trading_bot.runner import ResearchRunner
from trading_bot.simulation import BacktestConfig, BacktestEngine
from trading_bot.strategy import SMACrossoverStrategy


def test_research_runner_connects_csv_strategy_and_backtest(tmp_path):
    path = tmp_path / "bars.csv"
    path.write_text(
        "timestamp,open,high,low,close,volume\n"
        "2026-01-01T00:00:00Z,10,10,10,10,1\n"
        "2026-01-01T00:01:00Z,20,20,20,20,1\n"
        "2026-01-01T00:02:00Z,30,40,30,40,1\n",
        encoding="utf-8",
    )
    source = CsvOHLCVDataSource(
        path, InstrumentId("BTC-USD", "SIM"), BarInterval.MINUTE_1
    )
    runner = ResearchRunner(
        data_source=source,
        strategy=SMACrossoverStrategy(fast_period=1, slow_period=2),
        engine=BacktestEngine(
            BacktestConfig(
                initial_cash=Decimal("100"),
                fee_rate=Decimal("0"),
                slippage_rate=Decimal("0"),
            )
        ),
    )
    result = runner.run()
    assert result.trade_count == 1
    assert result.final_equity > result.initial_equity
