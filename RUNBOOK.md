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

The strategy is a simple starting point for Demo testing. It is not proven
profitable. The 2% stop-loss and 2.5% ROI target are provisional settings,
not guarantees or a recommendation for Live trading.

## One-time setup

1. Install and start Docker Desktop with Docker Compose v2.
2. Copy `.env.example` to `.env` if needed.
3. Add Bybit Demo Futures API key and secret. Grant contract read/trade only;
   do not grant withdrawal or transfer permissions.
4. Use a dedicated Demo Futures account with no manual positions or orders.
   Freqtrade may set the account position mode to One-way Mode.
5. After verifying the dedicated account, set
   `BYBIT_FUTURES_DEMO_ACCOUNT_CONFIRMED=true` in `.env`.
6. Confirm the account balance supports the exchange minimum contract sizes.
   The bot must skip pairs that cannot be traded with the configured stake.

## Start

From the repository root:

```bash
bash scripts/mac/run-demo.sh
```

Stop:

```bash
docker compose --env-file .env -f freqtrade/docker-compose.yml down
```

Keep the Mac awake and Docker Desktop running for continuous operation.

## Current limitations

- Never use Live API keys. Live trading is not configured or authorized.
- Existing Telegram webhook/controller code is preserved, but it is not yet
  connected to the Freqtrade runtime. Telegram control is not operational.
- Before unattended Demo use, verify API permissions, minimum order sizes,
  exchange stop-loss acceptance, and restart recovery.
- No Demo orders have been submitted by this migration branch.
