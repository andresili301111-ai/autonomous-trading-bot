# Autonomous Trading Bot

Python-first trading-system infrastructure deployed on Cloudflare Workers.
Market data is obtained from real public exchange APIs. The live runtime does
not generate synthetic prices, simulated fills, or pretend order confirmations.

## Verified public market-data integrations

The current REST adapters target:

- OKX Spot
- Kraken Spot
- Coinbase Exchange
- MEXC Spot
- KuCoin Spot
- Bitstamp
- Gemini
- Crypto.com Exchange
- Gate.io Spot
- Bitfinex Spot

A deployment smoke test calls the actual Worker endpoints and verifies that
each provider returns real completed OHLCV candles, chronological timestamps,
and positive prices. If an upstream exchange blocks the Worker or fails, the
adapter returns an error; it never replaces the missing response with fake
data. Supported intervals are 1m, 5m, 15m, 30m, 1h, 4h and 1d where the venue
supports them. Symbol formats differ by exchange.

Binance, Bybit and Deribit were excluded from the active provider registry after
the deployed Worker received geo/WAF denials from those services. They are not
reported as connected or substituted with another venue's data.

These are public market-data integrations over REST. Persistent WebSocket
streams are not yet implemented. One authenticated, read-only OKX account
adapter is implemented for balances, account configuration, positions and
pending orders; no exchange order endpoint is called by this adapter. Derivatives discovery is currently read-only on OKX EEA for
futures, perpetual swaps and options. The feed merges live instrument
metadata with exchange tickers; a missing ticker remains null rather than
being synthesized. The live snapshot endpoint also retrieves exchange ticker,
two-sided order book, mark price, underlying index, and—where applicable—
perpetual funding/open interest or option Greeks. The option surface endpoint
joins the live option catalogue with OKX's own fitted mark/bid/ask implied
volatilities and Greeks. It does not interpolate, extrapolate or fill missing
quotes. Both endpoints validate instruments against the current OKX EEA
catalogue.

## Telegram Mini App

A hand-authored, single-screen market monitor is served at /app. It uses no
frontend framework, dashboard kit, or prebuilt UI template. It displays the
latest completed candle from the selected exchange, service status, public
feed count, and account-connection state.

The app sends Telegram's raw initData to the backend. The backend verifies its
HMAC signature, freshness, and the configured owner ID on every private API
request. initDataUnsafe is not used for authorization.

The Telegram webhook accepts commands only from the configured owner ID and
only in a private chat. Other users are ignored. Commands:

- /start — owner welcome and Mini App button
- /app — open the Mini App
- /status — service and configured API-credential status
- /markets — live public spot market-data venues
- /derivatives — live OKX EEA futures, perpetual and options catalogue
- /account — authenticated OKX account snapshot (read-only key only)
- /help — command list


## Quantitative and derivatives engine

The research API includes deterministic, caller-input-driven calculations:

- European options: Black-76 for forward/futures underlyings and
  Black-Scholes-Merton for spot underlyings, with Greeks and bounded
  bisection implied-volatility inversion for both models.
- American vanilla options: Cox-Ross-Rubinstein binomial lattice with
  early-exercise checks at every node and finite-difference Greeks.
- Linear and inverse futures: contract-multiplier-aware PnL and funding
  cashflows with settlement currency made explicit.
- Spot-margin financing: simple accrued borrow interest from an explicit
  principal, rate, and elapsed time.
- Portfolio risk: sample covariance/correlation matrices, weighted portfolio
  variance, annualized volatility, historical VaR and expected shortfall.
- Pre-trade risk: explicit product permissions, account equity/collateral,
  venue-supplied initial margin, gross exposure, leverage, delta/vega/gamma
  limits, reduce-only mode and account halt conditions.
- Volatility: realized volatility, EWMA conditional variance and
  GARCH(1,1) conditional variance using caller-supplied calibrated parameters.

All return inputs, market prices, rates, option parameters and contract
multipliers must come from real exchange/account data or explicit operator
inputs. The mathematical endpoints do not create market prices, account
balances, orders or fills. Black-76 assumes European exercise and a
forward/futures underlying; it is not a universal model for every option
contract. Exchange-specific margin and liquidation calculations remain
disabled until exact contract tiers, fees, funding, collateral haircuts and
account mode are loaded from the relevant venue.

Additional endpoints:

- GET /derivatives/markets?exchange=okx&kind=option&family=BTC-USD&limit=100
- GET /derivatives/markets?exchange=okx&kind=future&family=BTC-USD&limit=100
- GET /derivatives/markets?exchange=okx&kind=perpetual&family=BTC-USDT&limit=100
- GET /derivatives/snapshot?exchange=okx&kind=perpetual&instId=BTC-USDT-SWAP&depth=5
- GET /derivatives/options/surface?uly=BTC-USD&limit=100 — live exchange-fitted option IV/Greeks surface
- POST /quant/option/black76
- POST /quant/option/black-scholes
- POST /quant/option/american-binomial
- POST /quant/option/implied-volatility — Black-76 implied-volatility inversion
- POST /quant/option/implied-volatility-bsm — Black-Scholes-Merton implied-volatility inversion
- POST /quant/option/portfolio-stress
- POST /quant/option/implied-volatility
- POST /quant/futures/pnl
- POST /quant/volatility
- POST /quant/portfolio/risk
- POST /risk/pretrade — fail-closed portfolio-level pre-trade approval; no order is submitted.

The historical backtest remains explicitly a historical simulation. It is not
presented as live execution, and the live order router remains disabled.

## Endpoints

- GET /health — service and configuration status.
- GET /engine/capabilities — implemented capabilities.
- GET /market-data/providers — public market-data adapters (ten configured venues; availability is checked by live smoke tests).
- GET /market-data/klines?exchange=mexc&symbol=BTCUSDT&interval=1m&limit=100 — live public OHLCV.
- GET /api/market-data?exchange=mexc&symbol=BTCUSDT&interval=1m&limit=100 — same market data, owner-authenticated for Mini App use.
- GET /api/overview — owner-authenticated service and connection status.
- GET /api/account/okx — owner-authenticated live OKX balances, positions,
  account configuration and pending orders (read-only API key).
- POST /engine/backtest — historical research analysis. This is a backtest, not a live trade.
- POST /risk/evaluate — deterministic risk decision using explicit input values.
- POST /telegram/webhook — private Telegram webhook.

Legacy /paper/sessions routes now return HTTP 410. The Paper Trading module,
simulated-fill logic, and minute Cron Trigger have been removed from the active
runtime and repository. Existing empty D1 paper tables are removed by
migrations/0002_remove_paper_simulation.sql.

## Required Cloudflare secrets

Configure these as encrypted Worker secrets, never in Git:

- TELEGRAM_BOT_TOKEN — token from BotFather.
- TELEGRAM_WEBHOOK_SECRET — Telegram webhook secret token.
- TELEGRAM_ALLOWED_USER_ID — numeric Telegram user ID of the sole owner.
  Without it, Telegram and Mini App access fail closed.
- OKX_API_KEY, OKX_API_SECRET, OKX_API_PASSPHRASE — optional encrypted
  credentials for read-only account state. Grant **Read** permission only;
  do not grant Trade or Withdraw permissions. Without all three, account
  status remains Not configured. These credentials are never stored in Git.

After secrets are configured, set the Telegram webhook to:

https://autonomous-trading-bot.fernjs44.workers.dev/telegram/webhook

Use the same value as TELEGRAM_WEBHOOK_SECRET as Telegram's secret_token.
Send /start in a private chat to receive the Mini App button and install the
per-chat menu button.

## Live trading boundary

**Real order execution is not yet implemented.** The ten spot adapters above
provide public market data only. The OKX private adapter reads account state
but does not create/cancel orders or manage live positions. A production order
router still requires exchange-specific order signing, exact tick/lot and
contract rules, idempotency, fill reconciliation, venue margin tiers, and an
explicitly approved numerical strategy/risk configuration. Never grant
withdrawal permission to a trading API key.

Historical backtesting remains a separate research function. It must not be
presented as live execution or as proof of profitability. No live order route
is exposed until the real broker layer has been implemented and verified.

## Development

Python 3.12+:

    python -m pip install -e ".[dev]"
    pytest
    ruff check .

Cloudflare build validation runs Python tests, Ruff, and a Python Worker dry
run. The deployment command also runs real HTTP smoke checks against the
deployed Worker and the exchange public APIs, including live derivative order
books, mark/index prices, funding, open interest and option Greeks.
