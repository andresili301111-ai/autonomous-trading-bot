# autonomous-trading-bot

A trading system project with a single active execution target under migration:
**Bybit Demo USDT Perpetual Futures, intraday only**, using the upstream
Freqtrade engine as a separate pinned container.

## Active execution profile

- Exchange: Bybit only.
- Market: USDT linear perpetual futures only.
- Mode: Bybit Demo API; not Freqtrade dry-run and not an internal paper simulator.
- Style: intraday, with 15m entries and 1h regime confirmation.
- Position: one open position, isolated margin, fixed 1x leverage.
- Configured stake: 10 USDT per position.
- Exchange-hosted market stop-loss required.
- No Spot, options, scalping, multi-day swing trading, or multi-exchange routing.

The Mac launcher is:

```bash
bash scripts/mac/run-demo.sh
```

It delegates to `scripts/mac/run-futures-demo.sh` and starts the pinned
Freqtrade container from `freqtrade/docker-compose.yml`. Docker Desktop and
a dedicated Bybit Demo Futures account are required. The launcher refuses to
start until `BYBIT_FUTURES_DEMO_ACCOUNT_CONFIRMED=true` is set in the ignored
local `.env`.

## Strategy baseline

`freqtrade/user_data/strategies/IntradayTrendRegime.py` is an original,
deterministic trend-pullback strategy:
- EMA(20)/EMA(50), RSI(14), ADX(14), ATR(14), and relative volume on 15m.
- EMA(20)/EMA(50) and ADX regime confirmation on 1h.
- Long and short entries only in the matching higher-timeframe trend.
- Three-hour maximum holding time.
- No DCA or position averaging.

This is not an ML model and has not been validated as profitable. ML is not
allowed to alter live parameters until it has separate training, walk-forward
validation, drift monitoring, and hard bounded-parameter controls.

## Safety and limitations

Freqtrade is used as an unmodified upstream container image; no Freqtrade
source is copied into this repository. Freqtrade is GPL-3.0-only, so review
its license before redistributing any combined runtime or image.

The Bybit Futures integration supports isolated margin and exchange-hosted
stop-loss orders. Freqtrade sets the account to One-way Mode on startup and
assumes a dedicated account with no manual trades. Never point it at a shared
account. A 10 USDT stake may be below the venue's minimum contract size; such
pairs must be skipped, never automatically upsized.

The existing Telegram webhook/controller is preserved and untouched.
Freqtrade Telegram polling is disabled in this migration increment to avoid
breaking an existing webhook. Telegram-to-Mac control remains a required
integration gate.

The migration PR is still a draft. No Demo order has been submitted and no
account settings or deployment have been changed. The old Spot Python modules
remain in the repository as inactive legacy code; the Mac launcher no longer
starts that Spot runtime in this branch.

## Research and analytics

The repository retains engine-neutral OHLCV contracts, historical research,
risk analytics, and walk-forward utilities. They are not the active Futures
execution engine. Historical results are estimates, not guarantees.

## Development

```bash
python -m pip install -e ".[dev]"
pytest
ruff check .
```
