# Autonomous Trading Bot

A Python-first research and paper-trading service deployed on Cloudflare Workers.
The system separates market data, deterministic strategy logic, simulation,
risk controls, analytics, persistent state, and optional notification adapters.

## Implemented

- Deterministic single-symbol, long-only historical backtesting.
- Public Binance Spot OHLCV ingestion (read-only; no exchange API keys).
- Closed-candle-only paper strategy evaluation with next-candle-open simulated fills.
- Persistent paper sessions and simulated fills in a dedicated Cloudflare D1 database.
- Per-minute Cron Trigger for paper-session updates.
- Explicit pre-trade order/position notional, daily-loss, drawdown, and position-count checks.
- Telegram webhook commands for service and paper-session status, with update deduplication.
- Return-risk analytics and chronological walk-forward window generation.
- GitHub CI and Cloudflare build validation.

## Service endpoints

- `GET /health` — service capabilities and configuration status.
- `GET /engine/capabilities` — implemented engine features.
- `GET /market-data/klines?symbol=BTCUSDT&interval=1m&limit=100` — public closed Binance candles.
- `POST /engine/backtest` — deterministic historical backtest.
- `POST /risk/evaluate` — stateless risk decision using fully explicit inputs.
- `POST /paper/sessions` — create a persistent paper session.
- `GET /paper/sessions/{id}` — read a paper session.
- `POST /paper/sessions/{id}/tick` — process any newly closed candles immediately.
- `POST /paper/sessions/{id}/pause`, `resume`, or `stop` — control a paper session.
- `POST /telegram/webhook` — Telegram status/help webhook.

Paper-session endpoints require `Authorization: Bearer <BOT_API_TOKEN>`.
The Telegram webhook requires the `TELEGRAM_WEBHOOK_SECRET` header and
`TELEGRAM_BOT_TOKEN` secret. The three secrets are intentionally not committed
to the repository.

## Paper session configuration

No trading strategy or risk values are silently assumed. A session must supply:

- Market: `symbol`, `interval`.
- Explicit strategy selection: `strategy = "sma_cross"` (the only paper strategy currently implemented).
- Strategy parameters: `fast_period`, `slow_period`, `quantity`.
- Simulation: `initial_cash`, `fee_rate`, `slippage_rate`.
- Risk: `max_order_notional`, `max_position_notional`,
  `max_daily_loss_fraction`, `max_drawdown_fraction`, `max_open_positions`.

A session is not created unless the operator explicitly selects `sma_cross` and supplies all strategy and risk values. The session warms its indicators from completed historical candles but does not
simulate trades before the session is created. Signals are generated at candle
close and can only be filled at the next candle open. All fills are simulated.

## Safety and limitations

**Live trading is not implemented and is disabled.** There are no exchange
credentials, broker adapters, authenticated order endpoints, leverage, or
withdrawal permissions in this Worker. Telegram only reports status and does
not accept trade commands.

Paper trading is a simulation, not proof of profitability. The current example
strategy is a long-only moving-average crossover. It does not model order-book
depth, market impact, funding, borrow, margin, exchange precision, outages, or
partial fills. Only Binance Spot public market data is connected. A paper
session is not automatically started until an operator supplies and confirms
its strategy and risk parameters and configures the API secret.

The risk manager is applied to simulated paper fills. Risk limits are explicit
inputs; they are never inferred from account balances or invented defaults.

## Development

Python 3.12+ is required.

```bash
python -m pip install -e ".[dev]"
pytest
ruff check .
```

Cloudflare build validation runs Python tests, Ruff, and a Python Worker dry run
before deployment. The D1 schema is in `migrations/0001_paper_and_telegram.sql`.
