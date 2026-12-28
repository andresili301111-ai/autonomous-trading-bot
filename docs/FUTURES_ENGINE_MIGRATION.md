# Bybit Futures Demo engine migration

## Approved target

- Exchange: Bybit only.
- Market: USDT-settled linear perpetual futures only.
- Execution environment: Bybit Demo API, with Demo credentials.
- Trading style: intraday only; no scalping and no multi-day swing trading.
- Signal timeframe: completed 15-minute candles.
- Regime timeframe: completed 1-hour candles.
- Position mode: one-way, isolated margin, 1x leverage for the first Demo stage.
- One open position at a time.
- Maximum configured stake: 10 USDT per position.
- Exchange-hosted market stop-loss is mandatory.
- Live trading is not configured.

## Engine choice

Use the upstream Freqtrade runtime as a separate, unmodified container image.
The project owns only its configuration and original strategy files under
`freqtrade/user_data`; no Freqtrade source code is copied or vendored.

This avoids silently incorporating Freqtrade's GPL-3.0-only source into this
repository. Review the upstream license before redistributing any combined
runtime or image.

Freqtrade's current exchange documentation explicitly lists Bybit Futures as
isolated-margin only and supports exchange-hosted market/limit stop-loss orders.
It also documents Bybit Demo through `exchange.demo_trading=true`, requiring
separate Demo API keys; Demo mode must not be combined with Freqtrade dry-run.

## Initial strategy baseline

`IntradayTrendRegime` is a deterministic trend-pullback baseline:
- 15m EMA(20)/EMA(50), RSI(14), ADX(14), ATR(14), and relative volume.
- 1h EMA(20)/EMA(50) and ADX regime confirmation.
- Long and short entries only in the matching 1h trend regime.
- Market stop-loss on Bybit; 2% maximum price stop.
- 2.5% ROI target and a three-hour maximum holding time.
- No DCA, no position adjustments, and 1x leverage.

This is not a validated profitable strategy. It is not an ML strategy. ML must
not modify live parameters until it has a separate training, validation,
walk-forward, drift-monitoring, and bounded-parameter approval process.

## Important limits and blockers

1. This branch is an integration increment, not a verified running bot.
2. The Bybit Demo API must be checked for linear-contract permissions,
   one-way position mode, isolated margin, market stop-loss acceptance, and
   actual minimum order sizes before enabling unattended operation.
3. A 10 USDT stake may be below the minimum notional for some contracts. The
   pairlist filters for liquidity, but minimum contract sizing still needs a
   live metadata preflight. Pairs that cannot meet venue minimums must be
   excluded, never silently upsized.
4. Freqtrade's documented Bybit integration assumes a dedicated subaccount.
   Do not mix manual positions/orders with this bot's account.
5. The existing Telegram webhook/controller is intentionally untouched here.
   Freqtrade's built-in Telegram polling is not enabled because taking over a
   token with an existing webhook could break the current Telegram interface.
   Telegram-to-Mac control must be connected and verified separately.
6. The existing Spot runtime must not be started after the Futures migration
   is accepted. Keep the old implementation only as inactive history until
   the Futures path passes its acceptance gates.

## Acceptance gates

- Validate configuration and strategy loading against the pinned Freqtrade
  image version.
- Run historical Futures backtests with fees, funding, leverage, liquidation,
  slippage, and conservative intrabar stop/target ordering.
- Verify Bybit Demo account identity and read/write permissions without
  withdrawal or transfer permissions.
- Submit no order until the user explicitly authorizes a small Demo contract
  test; verify the exchange accepted the position and exchange-hosted stop.
- Reconcile positions, orders, fills, and protective orders after restart.
- Only then enable unattended Demo entries.
