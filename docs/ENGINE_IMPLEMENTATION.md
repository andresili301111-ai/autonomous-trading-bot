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
