# Engine implementation boundaries

This update adds executable module boundaries rather than only a target diagram.

## Runtime ownership

- `application/lifecycle.py`: deterministic async lifecycle hooks.
- `engine/events.py` and `engine/event_bus.py`: versioned event envelopes and bounded in-process delivery with backpressure.
- `engine/signals.py`: strategy proposals are distinct from short-lived, Demo-scoped risk authorizations.
- `engine/risk_gate.py`: mandatory fail-closed authorization boundary; emergency stop is independent of strategy/ML.
- `execution/coordinator.py`: accepts only fresh, one-shot Demo authorizations; raw model proposals cannot be submitted.
- `exchanges/protocols.py`: venue-specific ports for metadata, account reads, order submission and cancellation.
- `strategy/contracts.py`, `ml/contracts.py`: strategy and model interfaces; validation and health are explicit concerns.
- `native/` and `cpp/`: optional pybind11 extension and CMake build for pure integer-input numerical processing.

## Event and signal lifecycle

Market adapters publish canonical events. Strategy/ML consumes immutable snapshots and emits a `SignalProposal`. The independent risk gate evaluates it against an externally sourced account snapshot and policy; it can reject or reduce quantity, but cannot increase it. Only a short-lived `ExecutionAuthorization` can reach the execution coordinator. Adapter responses must be converted into acknowledgement/fill/reject events and reconciled with exchange state.

## C++ boundary

The native module currently contains one deterministic primitive: normalized order-book depth imbalance. It accepts integer quantities to avoid silently converting binary floating-point prices or quantities. The Python package works without a compiler; the extension is optional until built. C++ does not contain risk policy, ML, exchange I/O, credentials, or order routing.

## Explicitly not implemented in this update

No authenticated Demo exchange adapter, private-account reconciliation implementation, persistent event database, model training/promotion service, or production daemon is enabled by these interfaces. Those require venue contract tests, secrets management, persistence/recovery tests, and an always-on Python host. There are no simulated fills and no live execution mode. The in-memory one-shot authorization cache is process-local and must be replaced with durable idempotency before production Demo operation.

## Cloudflare Demo runtime (implemented first slice)

The private PWA has a separate Cloudflare Python Worker for deterministic SMA(5/20) evaluation and Decimal risk checks, invoked over a private Service Binding/RPC. A TypeScript Durable Object owns persistent execution state, one-minute alarms, Bybit Demo REST calls, order intent, order/fill journal, OCO child-order reconciliation and exact fixed-point PnL accounting.

The current slice is intentionally narrower than the complete engine architecture above: Bybit Demo Spot only, one USDT-quoted symbol, one-minute candles, SMA entry with exchange-side 2% Stop Loss / 4% Take Profit OCO exits. Hard limits are 25 USDT/order, 100 USDT/position, 250 USDT gross non-cash exposure, 3% daily loss, 10% drawdown and 20% equity/order. Unknown order outcomes, missing or undersized OCO children, stale data and unrelated manual orders fail closed.

Start/Stop, cancel, manual reconciliation, credential rotation and final order submission are serialized. Generation checks prevent a stale market-data tick from submitting after Stop/restart. Stop disables new entries and cancels pending entry orders, but leaves exchange-side OCO protection active for existing positions; a stopped bot continues a read-only reconciliation alarm until fills and protective orders are terminal. Credential replacement/disconnect is blocked while a position, order or OCO bracket is active.

## Remaining boundaries

The full existing Python package (including its SQLAlchemy persistence, CCXT execution adapter, coordinator and native C++ extension) is not deployed unchanged inside Pyodide. The Cloudflare Python Worker is a pure compute service; exchange networking and durable state are handled by the TypeScript Worker and Durable Object. This avoids relying on native extensions, threads, local files or Python socket transports in Pyodide.

Derivatives, multi-symbol concurrency, trained ML model training/promotion, multi-exchange routing, a general production Python daemon and Live execution are not enabled. The SMA strategy is a baseline rule, not a trained model. Actual Bybit Demo attached OCO behavior, partial-fill handling and fee-currency accounting still require venue-level Demo validation before unattended operation can be considered production-ready.