# Autonomous Algorithmic Trading System

A Python-first research and backtesting framework. The architecture separates
strategy logic, normalized market data, and simulation from optional external
engines and broker gateways.

## Implemented

- Engine-neutral, timezone-aware OHLCV and strategy-intent contracts.
- CSV historical OHLCV loader with schema, timestamp, and numeric validation.
- Deterministic single-symbol, long-only event-driven backtester.
- Next-bar-open fills to avoid same-bar look-ahead execution.
- Configurable fees and slippage, cash checks, FIFO lot accounting.
- Equity curve, net return, maximum drawdown, win rate, and profit factor.
- Moving-average crossover example strategy.
- Tests and GitHub Actions CI for pytest and Ruff.

## Quick start

Install:

```bash
python -m pip install -e ".[dev]"
```

CSV format:

```csv
timestamp,symbol,open,high,low,close,volume
2026-01-01T00:00:00+00:00,ABC,100,105,98,103,12000
2026-01-02T00:00:00+00:00,ABC,103,107,101,106,15000
```

Example:

```python
from datetime import datetime, timezone
from decimal import Decimal

from autotrader.backtest import BacktestConfig, BacktestEngine
from autotrader.data import CSVDataProvider
from autotrader.strategies import MovingAverageCross

start = datetime(2026, 1, 1, tzinfo=timezone.utc)
end = datetime(2027, 1, 1, tzinfo=timezone.utc)

bars = CSVDataProvider("data/ABC.csv").get_bars("ABC", start, end, "1d")
strategy = MovingAverageCross("ABC", fast_period=5, slow_period=20)
result = BacktestEngine(
    BacktestConfig(
        initial_cash=Decimal("10000"),
        fee_rate=Decimal("0.001"),
        slippage_rate=Decimal("0.0005"),
    )
).run(strategy, bars)

print(result.metrics)
```

## Upstream architecture

See docs/INTEGRATION_PLAN.md for the researched roles and license boundaries of
NautilusTrader, VeighNa (vn.py), and QuantConnect LEAN. No upstream repository
is copied wholesale or represented as already connected.

## Safety and limitations

This is a research simulator, not a production trading system. It currently
supports one symbol and long-only positions, uses market fills at the next bar
open, and does not model partial fills, market impact, borrow costs, funding,
corporate actions, exchange calendars, or intrabar order execution. Open
positions are marked to market at the final close and are not force-liquidated.

No broker connection or real order submission is implemented. Backtest results
do not establish future performance or suitability for live capital.

## Development

```bash
python -m pip install -e ".[dev]"
pytest
ruff check .
```