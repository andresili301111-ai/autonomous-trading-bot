# Trading engine integration architecture

Status: initial architecture decision, 2026-12-26.

## Decision

Do not vendor or merge the full NautilusTrader, VeighNa, or QuantConnect LEAN
repositories into this codebase. They are independent platforms with different
runtime assumptions, languages, release cycles, and licensing obligations.

Build a small, engine-neutral domain layer in this repository. Add adapters only
behind explicit interfaces and only when a concrete use case is implemented and
tested.

## Responsibilities of the reference projects

### NautilusTrader — primary engine candidate

Use its event-driven model as the primary reference for the future execution
and simulation boundary: normalized market events, deterministic event ordering,
instrument/venue identity, portfolio state, order lifecycle, and consistent
simulation semantics.

Do not copy its Rust core. The upstream v1.231.0 tag inspected for this build
requires Python >=3.12,<3.15 and declares LGPL-3.0-or-later; its package metadata
classifies it as Beta. Our project currently supports Python >=3.10. Therefore
NautilusTrader is the leading future adapter candidate, but it is deliberately
not installed or pinned as a dependency yet. First raise/decide our minimum Python
version, review LGPL distribution implications, and run adapter contract tests
against an exact release. Do not mix v1 and v2 APIs.

Upstream: https://github.com/nautechsystems/nautilus_trader

### VeighNa — broker and algorithm workflow reference

Use VeighNa as a reference for gateway boundaries, event distribution, portfolio
strategy workflows, and execution algorithms such as TWAP and iceberg orders.
Do not import its GUI application or broker-specific gateways into the core.

Upstream: https://github.com/vnpy/vnpy

### QuantConnect LEAN — research and multi-asset reference

Use LEAN as a reference for separating data, securities/instruments, brokerage
models, reality modelling, and algorithm lifecycle. LEAN is a C# engine with
Python algorithm support; it is not a Python package that can simply be dropped
into this project's runtime.

Upstream: https://github.com/QuantConnect/Lean

## Proposed internal layers

1. domain: validated, engine-neutral market and trading value objects.
2. data: historical data sources, normalization, storage, and data-quality checks.
3. strategy: pure strategy logic; no broker or network calls.
4. simulation: deterministic event-driven backtest with explicit fees, slippage,
   fill assumptions, and no look-ahead.
5. portfolio and risk: positions, exposure, sizing, limits, and kill switch.
6. adapters: optional engine, exchange, broker, and data-provider integrations.
7. application: CLI and orchestration. Live execution remains out of scope until
   legal, security, and operational requirements are reviewed.

## Integration rules

- The internal domain model is authoritative; external models are mapped at adapter
  boundaries rather than leaking through the application.
- No credentials or real-money order submission in the initial project.
- Never claim backtest results predict future performance.
- Every adapter must have contract tests and a documented supported version.
- Pin optional dependencies; do not make all three platforms mandatory dependencies.
- Keep upstream notices and licenses with any source code actually copied.
- Prefer a narrow adapter or dependency over copying large source trees.
- Re-evaluate the choice using measured requirements before adding a runtime engine.

## Immediate implementation scope

The first change introduces only canonical market-domain objects and validation
tests. It does not claim that any upstream engine has been embedded, nor that a
complete trading bot exists yet.
