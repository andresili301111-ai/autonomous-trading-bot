# Bybit Demo Futures

## Trading setup

- Engine: upstream Freqtrade container; no copied Freqtrade source.
- Exchange: Bybit.
- Market: USDT linear perpetual Futures.
- Account: Bybit Demo only.
- Style: intraday, 15-minute candles, no scalping or multi-day positions.
- Strategy: EMA(20)/EMA(50) crossover with RSI(14) confirmation.
- Direction: Long and Short.
- Margin: isolated, fixed 1x leverage.
- Maximum open positions: one.
- Configured stake: 10 USDT; never auto-increase to satisfy exchange minimums.
- Exchange-hosted market stop-loss is mandatory.

## Persistence and retained integrations

Freqtrade uses Neon PostgreSQL for trade/order persistence through
FREQTRADE__DB_URL, supplied from the direct Neon URL in
MIGRATION_DATABASE_URL. The Freqtrade PostgreSQL driver is installed in the
small derived image. Freqtrade creates its own tables; existing Neon tables
are not reset or migrated by this profile.

The Backblaze B2 adapter, environment settings, and manual smoke-test workflow
are retained. B2 remains object storage and is not the Freqtrade trade database.

The existing Telegram webhook/controller and Cloudflare deployment are
preserved. They are not yet wired to the Freqtrade runtime. Do not claim that
Telegram controls this new engine until a bridge is implemented and tested.

## Strategy limits

This is a simple deterministic EMA/RSI baseline. It is not ML and has not been
shown profitable. The configured 2% stop-loss and 2.5% ROI target are
provisional Demo settings only.

## Acceptance checks still required

1. Validate JSON, shell, Python strategy loading, and the derived Docker image.
2. Verify Neon connectivity and that Freqtrade creates its tables without
   modifying existing tables.
3. Verify Bybit Demo account identity and read/trade permissions without
   withdrawal or transfer permissions.
4. Confirm contract minimums, isolated margin, 1x leverage, and exchange-side
   market stop-loss acceptance.
5. Only after explicit authorization, submit a small Demo order and confirm
   the exchange-side stop is present.
6. Restart the container and verify open positions, orders, and protective
   stops are correctly recovered.

No Demo order has been submitted by this branch. Live trading is not enabled.
