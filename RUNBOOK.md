# Runbook

## Active trading profile

- Engine: upstream Freqtrade container.
- Exchange: Bybit only.
- Market: USDT linear perpetual Futures.
- Mode: Bybit Demo API only; not dry-run or paper simulation.
- Strategy: EMA(20)/EMA(50) crossover with RSI(14) confirmation.
- Timeframe: 15 minutes; maximum holding time: four hours.
- Direction: Long and Short.
- Margin: isolated, leverage fixed at 1x.
- Maximum configured stake: 10 USDT.
- Maximum simultaneous positions: one.
- Exchange-hosted market stop-loss is required.
- No Spot, options, scalping, multi-day positions, or other exchanges.

The strategy is a simple Demo baseline, not proven profitable. The 2% stop-loss
and 2.5% ROI target are provisional settings, not guarantees or Live settings.

## Preserved services

- Neon PostgreSQL is used by Freqtrade for trade and order persistence. The
  runner requires the direct Neon URL in MIGRATION_DATABASE_URL. Freqtrade
  creates its own tables; it does not drop or reset existing tables.
- Backblaze B2 adapter, credentials, and manual upload/read/delete smoke test
  are retained. The B2 smoke test is separate from trading.
- Existing Telegram webhook/controller and Cloudflare deployment are retained.
  The Cloudflare controller still contains its previous Bybit Demo Spot
  execution path. It is separate from Freqtrade and is not a Futures control
  bridge. Do not run both trading paths at once.

## One-time setup

1. Install and start Docker Desktop with Docker Compose v2.
2. Copy .env.example to .env if needed. Never commit .env.
3. Set the direct Neon MIGRATION_DATABASE_URL (non-pooler host). The Freqtrade
   container uses this URL for its own trade tables.
4. Add Bybit Demo Futures API key and secret. Grant contract read/trade only;
   do not grant withdrawal or transfer permissions.
5. Use a dedicated Demo Futures account with no manual positions or orders.
   Freqtrade may set the account position mode to One-way Mode.
6. After verifying the dedicated account, set
   BYBIT_FUTURES_DEMO_ACCOUNT_CONFIRMED=true.
7. Ensure the account balance supports the exchange minimum contract sizes.
   Pairs that cannot meet venue minimums must be skipped, never upsized.

## Start

From the repository root:

    bash scripts/mac/run-demo.sh

Stop:

    docker compose --env-file .env -f freqtrade/docker-compose.yml down

Keep the Mac awake and Docker Desktop running for continuous operation.

## Limits

- Never use Live API keys. Live trading is not configured or authorized.
- Before unattended Demo use, verify API permissions, minimum order sizes,
  exchange stop-loss acceptance, and restart recovery.
- No Demo orders have been submitted by this migration branch.
