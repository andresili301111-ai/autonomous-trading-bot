# Upstream integration plan

This project uses the following three upstream projects as architectural references.
They are **not merged or copied wholesale** into this repository.

| Project | License reported by GitHub | Intended responsibility | Current state |
|---|---|---|---|
| [NautilusTrader](https://github.com/nautechsystems/nautilus_trader) | LGPL-3.0 | Optional event-driven engine backend | Researched; not connected |
| [VeighNa](https://github.com/vnpy/vnpy) | MIT | Optional gateway / execution adapter boundary | Researched; not connected |
| [QuantConnect LEAN](https://github.com/QuantConnect/Lean) | Apache-2.0 | Optional research and backtest backend | Researched; not connected |

## Why the projects are not copied into this codebase

They are complete systems with different runtimes and data models: NautilusTrader
is Rust-native with Python orchestration, VeighNa is a Python framework with
separately maintained gateway packages, and LEAN is primarily a C# engine with
Python algorithm support. Copying their repositories into one Python package
would create conflicting dependencies, duplicate responsibilities, and unclear
upgrade paths.

## Integration sequence

1. Keep the core domain contracts independent of any upstream engine.
2. Normalize market data into timezone-aware OHLCV bars and strategy actions
   into non-routable order intents.
3. Add one adapter at a time behind the contracts, with pinned versions,
   isolated optional dependencies, and adapter-specific tests.
4. Review the license of every separately installed gateway/plugin before
   enabling it. The top-level VeighNa license does not automatically settle
   licenses for all external gateway packages.
5. Keep live broker routing disabled until venue terms, legal requirements,
   credentials, and operational risk controls have been independently reviewed.

## First implementation

The src/autotrader/contracts.py module defines the engine-neutral data and strategy
interfaces. The src/autotrader/integrations.py module records the upstream selection and
integration boundary. These are local original interfaces, not copied upstream
implementations.

## Verification still required

The GitHub repository currently contains only the initial Python project
configuration. This branch adds a first package skeleton and unit tests, but
those tests must pass in CI before merge. No real broker connection, live order
submission, or profitable strategy is claimed.
