# Venue adapters and Demo capability verification

## Reused upstream components

The adapters are thin, venue-specific wrappers around the maintained CCXT Python
implementation. CCXT owns endpoint signing, rate limiting, market normalization,
REST methods and the supported WebSocket methods. The project owns the adapter
contracts, Demo-only boundary, Decimal conversion, capability reporting and
independent risk authorization.

- CCXT: https://github.com/ccxt/ccxt (MIT)
- CCXT manual: https://github.com/ccxt/ccxt/wiki/manual
- Bybit native SDK reference: https://github.com/bybit-exchange/pybit
- Binance connector reference: https://github.com/binance/binance-connector-python
- OKX SDK reference: https://github.com/okxapi/python-okx

No upstream SDK is copied into this repository. Venue SDKs are reference
implementations for endpoint-specific verification and fallback only.

## Adapter inventory

| Venue | Spot | Derivatives | Demo switch |
|---|---|---|---|
| Binance | `binance` / `enable_demo_trading(True)` | USD-M via `binance` with `defaultType=future` / Demo switch | CCXT Demo API |
| Bybit | `bybit` / `enable_demo_trading(True)` | linear/inverse via `bybit` / Demo switch | CCXT Demo API |
| OKX | `okx` / `set_sandbox_mode(True)` | swap/futures via `okx` / sandbox switch | simulated-trading header |

Binance's USD-M perpetual and delivery instruments are selected through CCXT's `future` product selector (symbols are normalized by CCXT); COIN-M is not yet a separate adapter in this slice. These are adapter configuration paths, not a claim that every product category,
symbol, account or endpoint is currently reachable on a venue's Demo service.
In particular, a successful CCXT environment switch does not prove that the
venue offers Demo Spot and Demo derivatives for the same instruments.

## Implemented read operations

- Market catalog and normalized base/quote/type/active/linear/inverse fields.
- Precision and amount/cost/price limits from CCXT market metadata.
- Authenticated Demo balance reads, returned as Decimal.
- Authenticated Demo positions for derivatives.
- Authenticated Demo open orders.
- Capability matrix from CCXT `has` and `features` metadata.
- Optional order-book WebSocket subscription when exposed by the installed
  CCXT build.

No order creation, cancellation, transfer, withdrawal or live environment is
exposed by these adapters. The matrix field `verified_on_demo` remains false
until a venue contract test actually calls the Demo endpoint.

## Credentials

Pass a `DemoCredentials` object built from environment variables or a secrets
manager. Never commit keys. Use Demo-only keys with read permissions for this
phase. The adapter will not accept credentials through the public capability
bootstrap, and no credentials are embedded in configuration or tests.

## Remaining verification

1. Run public REST discovery against all six configured market categories.
2. Run public WebSocket contract tests for each venue/category.
3. Save the exact market snapshot timestamp and venue response metadata.
4. Obtain separate Demo keys and test private balance/position/open-order reads.
5. Verify order types, trigger orders, precision, min/max amount and min/max
   notional per market category and per symbol.
6. Mark a capability verified only after the relevant Demo endpoint succeeds.
