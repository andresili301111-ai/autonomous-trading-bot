# Autonomous Algorithmic Trading System

A Python-first research and backtesting framework. The initial architecture keeps
strategy logic and normalized market-data contracts independent from optional
execution and backtesting engines.

## Current scope

- Engine-neutral OHLCV and strategy-intent contracts.
- Explicit registry of three researched upstream projects.
- Optional adapter architecture; no upstream repository is copied wholesale.
- Unit tests for core data validation.

## Upstream projects

See docs/INTEGRATION_PLAN.md for the roles, licenses, and integration boundaries
of NautilusTrader, VeighNa (vn.py), and QuantConnect LEAN.

## Safety boundary

Strategy outputs are **proposals only**. This repository does not currently
connect to brokers or submit real orders. Live execution remains disabled until
venue terms, legal requirements, credentials, and risk controls are reviewed.

## Development

```bash
python -m pip install -e ".[dev]"
pytest
ruff check .
```

The project is at an early foundation stage. Passing tests do not imply trading
performance, production readiness, or suitability for live capital.
