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

| Venue | Spot | Derivatives | Demo configuration |
|---|---|---|---|
| Binance | `binance` / `enable_demo_trading(True)` | USD-M via `binance` with `defaultType=future` / Demo switch | Separate Demo API |
| Bybit | `bybit` / `enable_demo_trading(True)` | linear/inverse via `bybit` / Demo switch | Separate Demo account and keys |
| OKX | `okx` / `set_sandbox_mode(True)` | swap/futures via `okx` / simulated-trading mode | Demo keys + passphrase; simulated header |

Binance's USD-M perpetual and delivery instruments are selected through CCXT's
`future` product selector. COIN-M is not yet a separate adapter in this slice.

## Environment and WebSocket notes

- **Binance:** Official Spot Demo documentation specifies REST at
  `demo-api.binance.com/api`, WebSocket API at `demo-ws-api.binance.com`,
  and public market streams at `demo-stream.binance.com`. Binance describes
  Spot and Futures Demo products, but the exact product endpoint/market family
  must be validated independently. Do not mix Demo credentials with legacy
  Testnet credentials.
- **Bybit:** Demo REST uses `api-demo.bybit.com`. Public market WebSockets
  use the regular public stream; Demo private streams use
  `stream-demo.bybit.com`. Bybit explicitly says WebSocket Trade is not
  supported in Demo. Not every private endpoint is available in Demo.
- **OKX:** Demo REST requests require the simulated-trading header. Demo
  WebSockets use the `wspap.okx.com` hosts rather than production public/private
  WebSocket hosts. The current adapter's CCXT sandbox switch must not be taken
  as proof that all WebSocket routes are Demo-routed; private WS routing needs
  a separate contract test.

Public market data and Demo account state are separate concerns. A public
WebSocket feed may be the exchange's regular market stream even when the
account's private REST endpoints are Demo-only.

## Implemented read operations

- Market catalog and normalized base/quote/type/active/linear/inverse fields.
- Precision and amount/cost/price limits from CCXT market metadata.
- Public REST ticker, order-book and OHLCV reads.
- Optional CCXT WebSocket ticker and order-book subscriptions, when exposed by
  the installed CCXT build.
- Authenticated Demo balance reads, returned as Decimal.
- Authenticated Demo positions for derivatives.
- Authenticated Demo open orders.
- Capability matrix from CCXT `has` and `features` metadata, including
  advertised order-type keys when supplied by the exchange class.

The order matrix is discovery metadata. It is not proof that a particular
symbol, account mode, order parameter or Demo endpoint accepts an order.
`verified_on_demo` remains false until the relevant Demo endpoint has been
exercised successfully.

## Credentials

Pass a `DemoCredentials` object built from environment variables or a secrets
manager. For example, load `BYBIT_DEMO_API_KEY` and
`BYBIT_DEMO_API_SECRET` with `DemoCredentials.from_env("BYBIT_DEMO")`.
OKX additionally requires `OKX_DEMO_API_PASSPHRASE`. Never commit keys. Use
Demo-only keys with read permissions for this phase. The adapter will not
accept credentials through the public capability bootstrap, and no credentials
are embedded in configuration or tests.

## Remaining verification

1. Run public REST discovery against all six configured market categories.
2. Run public WebSocket contract tests for each venue/category, recording
   whether each feed is regular public market data or Demo-specific.
3. Save exact market snapshots with UTC timestamp, exchange version and
   response metadata; include pagination for large instrument catalogs.
4. Obtain separate Demo keys and test private balance/position/open-order reads.
5. Verify order types, trigger orders, precision, min/max amount and min/max
   notional per market category and per symbol.
6. Mark a capability verified only after the relevant Demo endpoint succeeds.


## Official venue documentation

- Binance Spot Demo mode: https://developers.binance.info/en/docs/products/spot/demo-mode/general-info
- Binance Spot market streams: https://github.com/binance/binance-spot-api-docs/blob/master/web-socket-streams.md
- Bybit Demo service and supported private endpoints: https://bybit-exchange.github.io/docs/v5/demo
- Bybit public/private WebSocket endpoints: https://bybit-exchange.github.io/docs/v5/ws/connect
- OKX API v5 Demo services and simulated-trading requirements: https://my.okx.com/docs-v5/en/


## Decimal-safe market constraints

The adapter normalizes CCXT amount, price, cost and contract-size metadata to
decimal strings before exposing it to the engine. This is the boundary between
CCXT's float-shaped market metadata and the engine's Decimal-only risk checks.
A zero-valued limit is represented as unknown, not as a valid positive minimum;
the pre-trade gate therefore remains fail-closed when an exchange does not
publish a usable minimum.
