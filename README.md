# Autonomous Algorithmic Trading System

A Python-first research and backtesting framework. The architecture separates
strategy logic, normalized market data, simulation, risk checks, and analytics
from optional external engines and broker gateways.

## Implemented

- Engine-neutral, timezone-aware OHLCV and strategy-intent contracts with
  finite numeric validation.
- CSV historical OHLCV loader with schema, timestamp, and numeric validation.
- Deterministic single-symbol, long-only event-driven backtester.
- Next-bar-open fills to avoid same-bar look-ahead execution.
- Configurable proportional fees and slippage, cash checks, FIFO lot accounting.
- Optional deterministic volume-participation cap with remainder carried forward
  as partial simulated fills; unfilled end-of-run intents are returned explicitly.
- Bybit Demo Spot runtime with a deterministic EMA20/EMA50 + RSI14 + ATR14 strategy,
  an independent fail-closed portfolio risk policy, Neon persistence, B2 market-universe
  snapshots, order reconciliation, and exchange-attached TP/SL where the venue confirms support.
- Breakeven classification, average win/loss, expectancy, break-even win rate,
  payoff ratio, and profit factor.
- Explicit-input pre-trade notional, daily-loss, drawdown, and open-position
  checks (long-only).
- Stop-distance position sizing with explicit costs, multiplier, and lot step.
- Return-series annualized volatility, Sharpe, Sortino, historical VaR/CVaR,
  and maximum drawdown calculations.
- Rolling/anchored chronological walk-forward window generation.
- Optional read-only CCXT public market data for OHLCV, market metadata, and funding-rate snapshots.
- Funding-rate z-score analytics and OHLCV gap/order/duplicate diagnostics.
- Tests and GitHub Actions CI for pytest and Ruff.

- Modular async engine lifecycle, versioned event envelope and bounded event bus.
- Separate strategy/ML proposal, independent fail-closed risk gate and short-lived Demo-only execution authorization.
- Exchange adapter ports separated from strategy and execution orchestration.
- Optional C++17 numerical extension via CMake + pybind11; CI compiles and tests the native module.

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

## Safety and limitations

This repository contains a historical backtesting engine and a separate
Bybit Demo Spot execution runtime. The Demo runtime defaults to BTC/USDT only,
long-only, one open position, and a maximum 10 USDT entry notional. It uses
exchange Demo endpoints and submits actual Demo orders; it is not a paper-trading
simulator. New entries require exchange-attached stop-loss and take-profit
parameters. If the exchange adapter cannot confirm that protection is supported,
the entry is rejected. This does not make the system production-ready or imply
that the strategy is profitable. Live trading is not enabled by this runtime.

The backtester remains a simulator: volume participation is only a bar-volume
cap, not a real order-book queue or market-impact model. Open positions are
marked to market at the final close and are not force-liquidated. Risk checks
are a separately callable module in the backtesting path. Walk-forward utilities
create chronological windows but do not train or optimize strategies automatically.
Historical risk metrics are estimates, not guarantees.

Still missing are venue-aware market impact, funding/borrow, corporate actions,
exchange calendars, margin, multi-currency conversion, external cash-flow
adjusted returns, full walk-forward orchestration, multi-exchange execution,
Futures/options execution, and durable key revocation.

See `ARCHITECTURE.md`, `docs/RISK_ARCHITECTURE.md`, `TESTING.md`,
`RUNBOOK.md`, and `docs/PERFORMANCE_AND_RISK_FORMULAS.md` for assumptions
and acceptance gates. For the Mac Demo runtime, follow `RUNBOOK.md` and run
`bash scripts/mac/run-demo.sh` after configuring the ignored local `.env`.

## Development

```bash
python -m pip install -e ".[dev]"
pytest
ruff check .
```
