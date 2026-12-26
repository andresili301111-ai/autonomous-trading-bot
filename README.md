# Autonomous Trading Bot

A Python-first trading-system codebase deployed on Cloudflare Workers. Market
prices are obtained from real public exchange APIs. No market candle, quote, or
exchange response is fabricated by the deployed service.

## Real integrations currently implemented

The public market-data layer has direct REST adapters for:

- Binance Spot
- Bybit Spot
- OKX Spot
- Kraken Spot
- Coinbase Exchange
- Bitget Spot
- KuCoin Spot

All adapters normalize completed OHLCV candles to one schema, preserve the
exchange/source identity, reject unsupported intervals, and return provider
errors rather than substituting made-up values. Supported intervals are
1m, 5m, 15m, 30m, 1h, 4h and 1d where supported by the venue. Some venues have
different symbol conventions; Kraken and Coinbase commonly use USD pairs,
while OKX and KuCoin use dashed symbols.

The service currently uses public REST market data. It does not yet maintain
persistent WebSocket market streams or authenticated exchange account
connections.

## Telegram Mini App

A bespoke, single-screen market monitor is served at /app. It has no UI
framework or prebuilt dashboard template. It displays the latest completed
candle fetched from the selected exchange, service status, and paper-session
count. The Mini App can pause, resume, or stop existing paper sessions.

The app sends Telegram's raw initData to the backend. The backend verifies
Telegram's HMAC signature, freshness, and the configured owner ID on every
private API request. initDataUnsafe is not used for authorization.

The Telegram webhook accepts commands only from the configured owner ID and
only in a private chat. Other users are ignored. Commands:

- /start — owner welcome and Mini App button
- /app — open the Mini App
- /status — service status
- /markets — connected public market-data venues
- /pause — pause all paper sessions
- /resume — resume paused paper sessions
- /stop — stop all paper sessions
- /help — command list

## Endpoints

- GET /health — service and configuration status.
- GET /engine/capabilities — implemented capabilities.
- GET /market-data/providers — public market-data adapters.
- GET /market-data/klines?exchange=bybit&symbol=BTCUSDT&interval=1m&limit=100 — live public OHLCV.
- GET /api/market-data?exchange=binance&symbol=BTCUSDT&interval=1m&limit=100 — same market data, owner-authenticated for Mini App use.
- GET /api/overview — owner-authenticated service/session status.
- POST /api/sessions/control — owner-authenticated paper-session controls.
- POST /engine/backtest — historical research/backtesting.
- POST /risk/evaluate — deterministic risk decision using explicit input values.
- POST /paper/sessions — create a persistent paper session.
- GET /paper/sessions/{id} — read a paper session.
- POST /paper/sessions/{id}/tick — process new closed candles.
- POST /paper/sessions/{id}/pause, resume, or stop — paper-session controls.
- POST /telegram/webhook — private Telegram webhook.

Paper-session endpoints still require Authorization: Bearer <BOT_API_TOKEN>.
Mini App API endpoints require Authorization: tma <Telegram initData>.

## Required Cloudflare secrets

Configure these as Worker secrets, never in Git:

- TELEGRAM_BOT_TOKEN — token from BotFather.
- TELEGRAM_WEBHOOK_SECRET — Telegram webhook secret token.
- TELEGRAM_ALLOWED_USER_ID — your numeric Telegram user ID. Without it,
  Telegram and Mini App access fail closed.
- BOT_API_TOKEN — separate random bearer token for the legacy paper API.

After secrets are configured, set the Telegram webhook to:

https://autonomous-trading-bot.fernjs44.workers.dev/telegram/webhook

Use the same value as TELEGRAM_WEBHOOK_SECRET as Telegram's secret_token.
Send /start in a private chat to receive the Mini App button and install the
per-chat menu button.

## Important boundaries

**Real exchange order execution is not implemented and remains disabled.**
The seven exchange adapters above are public market-data adapters only; they
do not read private balances, create/cancel orders, or manage positions on an
exchange. Authenticated trading requires exchange-specific API credentials
with the minimum necessary permissions, venue-specific signing, precision and
lot-size handling, reconciliation, idempotency, and an explicitly approved
strategy/risk configuration. Never grant withdrawal permission.

Backtesting and the separate Paper Trading subsystem are simulations by
definition. They are clearly labeled as such and must not be presented as live
fills. The Mini App's exchange prices are real public exchange data. The live
order path is not represented as working until it is actually implemented and
verified against an exchange.

## Development

Python 3.12+:

    python -m pip install -e ".[dev]"
    pytest
    ruff check .

Cloudflare build validation runs Python tests, Ruff, and a Python Worker dry
run. The D1 schema is in migrations/0001_paper_and_telegram.sql.
