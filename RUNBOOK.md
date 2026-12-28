# Autonomous Trading Engine runbook

## Mac Demo Trading — Bybit USDT Perpetual Futures only

The active target is the upstream Freqtrade 2026.11 engine running as a
separate Docker container. The project supplies its own deterministic
intraday strategy and configuration; it does not vendor Freqtrade source.

Trading scope:
- Bybit only; USDT-settled linear perpetual futures only.
- Bybit Demo API only. Freqtrade `dry_run` is disabled; orders go to Bybit
  Demo endpoints, not to an internal paper simulator.
- 15m entries with 1h trend/regime confirmation.
- Long and short, one open position maximum.
- Isolated margin, 1x leverage.
- Maximum configured stake: 10 USDT.
- Exchange-hosted market stop-loss is mandatory.
- 2.5% ROI target, 2% hard stop, and a 3-hour time stop.
- Global MaxDrawdown entry protection is configured at 1% over a rolling
  96-candle (24-hour) lookback. This is not a guaranteed daily-loss ceiling.
- No scalping, Spot, options, or other exchanges.

## One-time setup

1. Install and start Docker Desktop for Intel macOS. Docker Compose v2 must
   work from Terminal.
2. Copy `.env.example` to `.env` if needed. Keep `.env` private with
   permissions 600.
3. Add a **Bybit Demo Trading** API key and secret. The key must have contract
   read/trade permissions and must not have withdrawal or transfer permissions.
4. Use a dedicated Demo Futures account/subaccount for this bot. It must have
   no manual open positions or open orders. Freqtrade assumes it owns the
   account and sets the account position mode to One-way Mode on startup.
5. Only after verifying those conditions, set
   `BYBIT_FUTURES_DEMO_ACCOUNT_CONFIRMED=true` in `.env`. The launcher refuses
   to start without this explicit confirmation.
6. Confirm the Demo account has enough USDT to satisfy the minimum contract
   sizes. A 10 USDT stake may be below minimum size for some contracts; the
   bot must skip those markets and must never increase the stake automatically.

## Start

From the repository root:

```bash
bash scripts/mac/run-demo.sh
```

The legacy command delegates to the Futures runner. It no longer launches the
old Spot Python runtime. The runner validates Docker, the Compose file, and the
explicit account confirmation, then starts the pinned Freqtrade container and
follows its logs.

To stop the container:

```bash
docker compose --env-file .env -f freqtrade/docker-compose.yml down
```

Docker is configured with `restart: unless-stopped`. The Mac and Docker
Desktop must remain awake and online for continuous operation.

## Safety and current limitations

- Never use Live API keys. The config has `dry_run=false` and
  `exchange.demo_trading=true`; this combination is intentional and required
  for actual Bybit Demo orders.
- Do not use the same Demo account for manual trades. Reconciliation and
  account ownership assumptions require a dedicated account.
- Bybit Futures support in Freqtrade is isolated-margin only. The engine
  configures 1x leverage and requires exchange-hosted market stop-loss.
- The 10 USDT stake can be rejected by Bybit minimum contract quantity/notional
  rules. It is not automatically increased.
- The strategy is a deterministic research baseline, not a validated
  profitable system and not an ML model. No LLM makes trading decisions.
- The existing Telegram webhook/controller is preserved and untouched.
  Freqtrade's built-in Telegram polling is not enabled in this increment;
  Telegram-to-Mac control still needs a safe bridge. Do not change the existing
  webhook or reuse its token for polling until that bridge is implemented.
- No Demo order has been submitted by this migration branch. Before unattended
  use, validate Demo permissions, one-way/isolated account settings, actual
  minimum order sizes, exchange-hosted stop-loss acceptance, and restart
  recovery. The migration PR remains a draft until these gates pass.
- Live trading is not configured or authorized.

## Development validation

```bash
python -m pytest -q tests/test_freqtrade_profile.py
docker pull freqtradeorg/freqtrade:2026.11
```

The GitHub workflow also loads the strategy using the pinned upstream image.
