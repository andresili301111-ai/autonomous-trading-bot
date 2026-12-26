# Cloudflare Python Worker

## Runtime boundary

The Cloudflare Worker runs the repository's Python research core using
Cloudflare Python Workers (Pyodide). Its entry point is `src/entry.py`, beside
the `src/autotrader` package, so the complete Python package is bundled as
local Worker modules.

The Worker imports contracts, the CSV data adapter, example strategy,
deterministic backtester, risk manager, analytics, walk-forward utilities,
and integration catalog.

This is a research/backtesting service, not a live trading engine. It does not
connect to an exchange, submit orders, persist account/risk state, or run an
autonomous strategy. The risk manager remains a separate deterministic
component and is not silently bypassed or represented as a live execution
guard.

## Endpoints

- `GET /health`: runtime and loaded-module health.
- `GET /engine/capabilities`: implemented research features and explicit gaps.
- `POST /engine/backtest`: run the existing moving-average research strategy
  against caller-supplied OHLCV bars.
- `POST /telegram/webhook`: deliberately returns HTTP 503 until a real
  Telegram update handler and durable idempotency store are implemented.

The backtest request must explicitly supply `symbol`, `bars`,
`fast_period`, `slow_period`, `quantity`, `initial_cash`, `fee_rate`,
and `slippage_rate`. Each bar must include an ISO-8601 timezone-aware
`timestamp` and numeric `open`, `high`, `low`, `close`, and `volume`.

## Build and deploy

```bash
uv sync --group dev
uv run pywrangler dev
uv run pywrangler deploy
```

## Deferred before paper/live trading

- Exchange market-data and authenticated trading adapters.
- Telegram command/update handler and durable update deduplication.
- Durable account, position, order, and risk state.
- Venue-specific precision, fees, funding, margin, and permission checks.
- Paper-trading lifecycle and reconciliation.
- Explicitly approved strategy and risk parameters.

Never enable live execution until these components have independent tests and
operational safeguards.
