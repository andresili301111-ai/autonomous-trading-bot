"""Application-level orchestration for offline research runs."""

from __future__ import annotations

from dataclasses import dataclass

from trading_bot.data import CsvOHLCVDataSource
from trading_bot.ports import Strategy
from trading_bot.simulation import BacktestEngine, BacktestResult


@dataclass(slots=True)
class ResearchRunner:
    """Connect a historical data source, pure strategy, and simulator."""

    data_source: CsvOHLCVDataSource
    strategy: Strategy
    engine: BacktestEngine

    def run(self) -> BacktestResult:
        bars = self.data_source.load_bars()
        return self.engine.run(bars, self.strategy)
