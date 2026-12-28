# autonomous-trading-bot

A minimal Bybit Demo Futures bot using the upstream Freqtrade engine.

## Trading profile

- Bybit USDT linear perpetual Futures only.
- Bybit Demo API only; no Live trading.
- Intraday, 15-minute candles.
- One open position, isolated margin, fixed 1x leverage.
- Maximum configured stake: 10 USDT.
- Exchange-hosted market stop-loss required.
- One strategy: EMA(20)/EMA(50) crossover with RSI(14) confirmation.
- No Spot, options, scalping, multi-day trading, or other exchanges.

The strategy is a simple baseline, not a proven profitable system and not ML.
The 2% stop-loss and 2.5% ROI target are provisional Demo settings.

## Services kept

- Neon PostgreSQL is the active Freqtrade trade database. The bot uses the
  direct Neon connection URL; it creates its own tables and does not reset the
  existing database.
- Backblaze B2 configuration, adapter, and manual storage smoke test remain
  in the repository. B2 is object storage, not the trading database.
- Telegram webhook/controller source and deployment remain unchanged. The
  retained Cloudflare controller still contains the previous Bybit Demo Spot
  execution path; it is separate from Freqtrade and is not a Futures control
  bridge. Do not run both trading paths at once.

## Run on Mac

Install and start Docker Desktop with Docker Compose v2. Copy .env.example
into .env if needed. Set the direct Neon MIGRATION_DATABASE_URL, Bybit Demo
Futures API credentials, and B2 credentials if you use the B2 storage check.
Use a dedicated Bybit Demo Futures account with no manual open positions or
orders. Only after confirming that condition, set
BYBIT_FUTURES_DEMO_ACCOUNT_CONFIRMED=true.

Start:

    bash scripts/mac/run-demo.sh

Stop:

    docker compose --env-file .env -f freqtrade/docker-compose.yml down

Keep the Mac awake and Docker Desktop running. The container restarts after
process failure while Docker remains available; this does not protect against
Mac shutdown, sleep, or network loss.

## Safety

- Never use Live API keys.
- Do not grant withdrawal or transfer permissions.
- Markets that cannot be traded with the configured stake must be skipped,
  never automatically upsized.
- No Demo orders have been submitted by this migration branch.
