# autonomous-trading-bot

A minimal Bybit Demo trading bot using the upstream Freqtrade engine.

## What it does

- Bybit only.
- USDT-settled perpetual Futures only.
- Bybit Demo API only; no Live trading.
- Intraday strategy on 15-minute candles.
- One open position at a time, isolated margin, fixed 1x leverage.
- Maximum configured stake: 10 USDT.
- Exchange-hosted market stop-loss is required.
- No Spot, options, scalping, multi-day trading, or other exchanges.

## Strategy

The strategy is intentionally simple: EMA(20)/EMA(50) crossover with an RSI(14)
confirmation. It can open Long or Short positions and closes on an opposite EMA
cross, a stop-loss/ROI exit, or a four-hour time limit.

This is a basic Demo baseline, not a proven profitable strategy and not ML.
Do not enable Live trading based on this strategy.

## Run on Mac

Install and start Docker Desktop, then configure the Bybit Demo Futures API
credentials in the local ignored `.env` file. Use a dedicated Demo Futures
account with no manual open positions or orders. Only after confirming that
condition, set `BYBIT_FUTURES_DEMO_ACCOUNT_CONFIRMED=true`.

Run:

```bash
bash scripts/mac/run-demo.sh
```

The runner starts the pinned upstream Freqtrade container. Keep the Mac awake
and Docker Desktop running. Stop it with:

```bash
docker compose --env-file .env -f freqtrade/docker-compose.yml down
```

## Important

- Never use Live API keys.
- The configured 10 USDT stake may be below exchange minimums; markets that
  cannot accept it must be skipped, never automatically upsized.
- The strategy and risk values are initial Demo settings and require testing.
- Existing Telegram webhook code is preserved, but this Freqtrade profile is
  not yet connected to it. Do not treat Telegram control as operational.
- No Demo orders have been placed by this migration branch.
