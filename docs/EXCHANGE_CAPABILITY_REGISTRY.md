# Exchange capability registry

The first implementation uses CCXT's own advertised `has` and `features` metadata.
It does not invent a universal order-type list and does not send orders.

## Environment boundary

- The default environment is `DEMO`; callers must explicitly request `TESTNET`.
- `TESTNET` calls CCXT `set_sandbox_mode(True)`.
- `DEMO` calls the separate `enable_demo_trading(True)` method where the installed
  exchange class exposes it.
- `LIVE` is intentionally not an accepted environment.
- If the requested environment switch is absent, setup fails closed.
- The public capability bootstrap rejects API credentials. Authenticated Demo
  access will be implemented separately, with explicit secret handling.

CCXT documents that sandbox mode must be enabled immediately after client
construction and that Demo and testnet can be distinct venue environments.
See https://docs.ccxt.com/docs/manual.

## Capability interpretation

The registry preserves CCXT's support markers:
- `true`: CCXT advertises the operation;
- `false`: CCXT advertises it as unsupported;
- `"emulated"`: CCXT implements it by emulation;
- `null`: no positive support declaration.

For order entry, the registry records the exchange/market-specific
`features[market_type]` subtree. Derivatives retain separate linear/inverse
capability branches. These flags are discovery metadata, not proof that a
particular account, symbol, order parameter or Demo endpoint accepts a request.

Before any Demo execution adapter is enabled, add contract tests against each
venue's Demo environment for market metadata, balance/position reads, order
types, precision, partial fills, cancel/replace, conditional SL/TP, leverage,
position mode, rate limits and reconnect reconciliation.

## Current status

This is read-only capability discovery and safe environment selection. It does
not add credentials, private account reads, order submission, or simulated fills.
