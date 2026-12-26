# Autonomous Trading Bot

An offline-first research and backtesting project for systematic trading strategies.
The current implementation is a research prototype, not a live trading bot.

## Current capabilities

- Canonical, validated OHLCV bars and instrument identifiers.
- CSV historical-data ingestion with timezone normalization and duplicate checks.
- Protocol-based boundaries for data sources, strategies, and simulation engines.
- Long/flat SMA crossover example strategy.
- Next-bar-open simulation to avoid same-bar look-ahead execution.
- Configurable proportional fees and adverse slippage.
- Equity curve, total return, and maximum drawdown calculation.
- Automated tests and CI across supported Python versions.

## Architecture

- `domain.py`: engine-neutral market objects and invariants.
- `ports.py`: contracts for data sources, strategies, and simulation engines.
- `data.py`: CSV historical-data adapter.
- `strategy.py`: pure strategy implementations.
- `simulation.py`: deterministic single-instrument simulator.
- `runner.py`: offline research workflow orchestration.

The architecture takes design inspiration from NautilusTrader (event-driven
simulation), VeighNa (gateway and execution boundaries), and QuantConnect LEAN
(research and market-model separation). Their source code is not vendored into
this repository.

## Requirements

Python 3.10 or newer.

Install:

```bash
python -m pip install -e ".[dev]"
```

Run tests:

```bash
python -m pytest -q
```

Run lint:

```bash
python -m ruff check .
```

## Input data

CSV files must contain these columns:

```csv
timestamp,open,high,low,close,volume
2026-01-01T00:00:00Z,100,102,99,101,12.5
2026-01-01T00:01:00Z,101,103,100,102,8.2
```

Timestamps must be ISO-8601 and timezone-aware. Prices and volume are parsed as
decimal values. Bars are sorted by timestamp; duplicate timestamps are rejected.

## Research limitations

The current simulator is intentionally small. It assumes complete fills at the
next bar open and models proportional fees and adverse proportional slippage.
It does not yet model order-book depth, partial fills, queue priority, latency,
funding, borrow, market impact, multiple instruments, portfolio constraints,
corporate actions, or exchange outages. Results are not evidence of future
profitability. Validate strategies out of sample and with realistic market data.

## External engine integration

NautilusTrader is the leading future engine-adapter candidate, but is not yet a
runtime dependency. The inspected v1.231.0 package requires Python >=3.12,<3.15
and is LGPL-3.0-or-later; this project currently supports Python >=3.10.
See [the integration decision](docs/architecture/ENGINE_INTEGRATION.md) and
[third-party notices](THIRD_PARTY_NOTICES.md) before any code reuse or bundling.

No exchange credentials, real-money execution, or live trading are included.
