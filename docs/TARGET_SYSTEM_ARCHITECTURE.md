# Target System Architecture — Python Engine + C++ Core

Status: architecture plus initial executable boundaries implemented. The Python/C++ module skeleton, event contracts, risk gate, execution authorization boundary and native build are now present. Venue execution, durable persistence, model lifecycle and production runtime remain unimplemented; no exchange execution is enabled by this document.

## 1. Architecture decision

Build a modular, single-deployment trading engine first. Keep the existing Cloudflare Worker as the web/API edge and run the Python trading engine as a separate persistent service. Compile the C++ core as an in-process Python extension. Do not introduce microservices or a distributed message broker until measured load or independent deployment requirements justify them.

The target is Python-first:
- Python owns orchestration, exchange I/O, ML lifecycle, risk policy, persistence workflows, and application services.
- C++ owns only measured CPU- or latency-sensitive primitives: market-data normalization helpers, order-book feature calculations, rolling numerical transforms, and deterministic high-throughput event processing.
- The C++ core is not an exchange matching engine and does not simulate fills for Demo trading.
- The exchange remains authoritative for orders, fills, balances, positions, and conditional orders.

## 2. System boundaries

~~~text
Web UI
  |
  v
Cloudflare Worker / D1 (auth, API edge, UI state; no long-running ML)
  |
  | authenticated control/status API
  v
Python Engine (persistent process)
  |-- Application / lifecycle controller
  |-- Market Data Service
  |-- Strategy + ML inference service
  |-- Independent Risk Manager (fail-closed)
  |-- Execution Coordinator
  |-- Exchange Adapter Registry
  |-- Portfolio / Reconciliation
  |-- Persistence + Audit Log
  |-- Observability
  |
  +---- pybind11 ---- C++ Core (native library)
  |
  +---- REST / WebSocket ---- Exchange Demo APIs
~~~

The Python Engine must run on a persistent host. Cloudflare Workers are not the Python ML runtime and must not be represented as a permanent trading daemon.

## 3. Repository layout target

~~~text
src/autotrader/
  application/       # startup, shutdown, lifecycle, dependency composition
  domain/            # canonical instruments, orders, fills, positions, events
  data/              # market data contracts, CCXT public data, quality checks
  strategy/          # strategy interfaces and signal generation
  ml/                # features, training, inference, model registry and validation
  risk/              # hard limits, pre-trade gates, kill switch
  execution/         # order state machine, idempotency, retries, reconciliation
  exchanges/         # adapter protocol, capability matrix, venue implementations
  portfolio/         # balances, positions, exposure and PnL
  persistence/       # repositories, event journal, checkpoints
  api/               # engine control/status API for the Worker
  observability/     # structured logs, metrics, health and audit events
cpp/
  CMakeLists.txt
  include/nerith/
  src/
  bindings/          # pybind11 module
  tests/
web/
  src/               # UI
  worker/            # Cloudflare edge/API only
docs/
  TARGET_SYSTEM_ARCHITECTURE.md
tests/
  unit/
  integration/
  contract/
  replay/
~~~

This is the target organization, not a claim that these directories or services already exist. Move existing modules incrementally behind stable interfaces; do not perform a broad rewrite in one change.

## 4. Responsibility and reuse map

| Layer | Responsibility | Reuse candidate | Decision |
|---|---|---|---|
| Web/API edge | Authentication, control/status, UI delivery | Existing Cloudflare Worker | Keep; never host the trading daemon here |
| Python application | Lifecycle, orchestration, service composition | Existing Python package; patterns from NautilusTrader | Keep Python as control plane |
| Exchange connectors | REST, WebSocket, order lifecycle, balances | Hummingbot connector implementations; CCXT for public market data only | Evaluate adapters individually; do not import the whole Hummingbot app blindly |
| Trading engine patterns | Event-driven state, typed domain model, cache, reconciliation | NautilusTrader | Use as architecture/reference or optional backend; not direct C++ core |
| ML | Training, inference, experiment tracking | LightGBM + scikit-learn; MLflow | Preferred initial stack; model output is only a proposal |
| Python/C++ bridge | Native extension and type conversion | pybind11 + CMake | Preferred bridge |
| C++ event queue | Bounded/high-throughput internal handoff where benchmarks justify it | moodycamel::ConcurrentQueue | Candidate only; explicitly handle ordering, backpressure and shutdown |
| Persistence | Durable event/audit history, checkpoints | PostgreSQL + SQLAlchemy/Alembic | Candidate; select after deployment and recovery requirements are tested |
| API contracts | Typed internal Python contracts | Existing dataclasses/Protocols; Pydantic may be used at external API boundaries | Preserve canonical domain contracts; avoid duplicate models |

### Upstream projects and licensing

- Hummingbot: Apache-2.0 for the main framework; official documentation describes standardized exchange connectors and REST/WebSocket integration. Reuse must be limited to individually reviewed connector modules and their transitive dependencies. Verify each connector's current Demo/testnet support and regional availability before enabling it.
- NautilusTrader: LGPL-3.0; production-grade event-driven trading architecture with Python control plane and a Rust core exposed through PyO3. It is not a C++ core and does not use pybind11. Do not combine its Rust runtime with a separate C++ runtime without a demonstrated need.
- pybind11: BSD-style/BSD-3-Clause; use as the Python/C++ binding layer.
- LightGBM: MIT; use for initial tabular financial ML experiments.
- moodycamel::ConcurrentQueue: BSD-style license; optional internal queue only after concurrency and ordering tests.
- Any additional dependency must have its exact repository, pinned version/commit, license expression, transitive license review, maintenance status, platform support, and security posture recorded before adoption.

## 5. Python Engine modules

### Application / lifecycle
Owns process startup, graceful shutdown, dependency injection, configuration validation, health state and recovery orchestration. It starts in read-only mode. Demo execution can be enabled only after credentials, venue mode and risk configuration are validated.

### Market data
Owns public/private stream clients, REST backfill, symbol metadata, time synchronization, rate limits, reconnects and REST reconciliation. Normalize exchange payloads into canonical domain events. Reject stale, duplicated, malformed or out-of-order data according to explicit policy.

### Strategy and ML
Strategies consume immutable market snapshots/features and emit a typed SignalProposal. ML may choose direction, confidence and a proposed size/parameter set, but cannot modify risk limits, enable execution, or call exchange methods. Training data must be time-ordered; validation must prevent leakage and include walk-forward evaluation.

### Independent Risk Manager
The risk manager is a separate mandatory gate between proposals and execution. It owns maximum exposure, per-position size, daily loss, drawdown, leverage, symbol allowlists, order-rate limits, stale-data checks, model-health checks and emergency stop. ML cannot write risk configuration. Any missing/stale state, risk-service error, unknown venue capability or failed reconciliation blocks new orders (fail-closed).

### Execution Coordinator
Owns the order state machine and only sends orders after a risk-approved, immutable ExecutionAuthorization. Use stable client order IDs/idempotency keys. Handle acknowledgement, partial fill, fill, cancel, replace, reject, timeout and unknown outcome states. On timeout, query the exchange before retrying; never blindly resubmit.

### Exchange adapters
Expose a canonical protocol while preserving venue-specific capabilities. Maintain a capability matrix keyed by exchange, account mode, market type and instrument. Do not advertise order types, reduce-only, attached stop/TP, hedge mode or leverage controls unless verified against that exact venue/account configuration. Spot cannot open short positions. Futures leverage is hard-capped at 2x by independent risk policy.

### Portfolio and reconciliation
The exchange is the source of truth for balances, positions, open orders and fills. At startup/reconnect, reconcile all of them before enabling new entries. Persist local intent and observed venue events separately; never assume local state is authoritative.

### Persistence and audit
Append-only audit records for signals, features/model version, risk decisions, authorizations, requests, acknowledgements, fills, cancels, reconciliation and operator actions. Persist checkpoints, but rebuild/verify runtime state against the exchange after restart.

## 6. C++ Core and pybind11 boundary

C++ is a native library, not a second autonomous bot process in the first phase.

Initial native responsibilities:
- bounded, deterministic transformations of market data;
- order-book imbalance / microstructure feature calculations;
- rolling statistics and other profiled numerical hot paths;
- typed event batch processing where benchmarks show Python overhead is material.

Keep exchange networking, credentials, ML model lifecycle, risk policy configuration, and order submission in Python initially. Do not move safety policy into a native black box.

Binding rules:
- expose a small stable API (for example process_market_batch, compute_book_features, version);
- use explicit integer ticks / scaled integers or decimal-safe boundary conversion for prices and quantities; never silently round binary floats into order quantities;
- transfer immutable batches rather than making one Python↔C++ call per tick;
- validate inputs at the boundary and translate native errors into typed Python exceptions;
- release the GIL only around pure native work that does not access Python objects;
- do not retain borrowed Python references in native worker threads;
- make shutdown/join deterministic; no detached native threads;
- benchmark end-to-end latency and correctness before expanding C++ scope.

Build with CMake and pybind11. CI must compile and test the extension on Linux, macOS (Apple Silicon and Intel if supported), and Windows before it is considered portable.

## 7. Data, event and signal contracts

Use versioned, typed domain events. Minimum envelope:

~~~text
event_id          UUID
event_type        enum/string
schema_version    integer
occurred_at       UTC timestamp
received_at       UTC timestamp
source            exchange/service/module
venue             optional exchange identifier
account_mode      DEMO | LIVE (LIVE disabled in this product phase)
instrument_id     canonical instrument identifier
sequence          source or local monotonic sequence where available
correlation_id    workflow correlation
causation_id      parent event
payload           event-specific typed body
~~~

Core event families:
- Market: Trade, Quote, OrderBookDelta, OrderBookSnapshot, Candle, FundingRate, InstrumentMetadata.
- Strategy/ML: FeatureVector, SignalProposal, ModelHealthChanged, ModelCandidateEvaluated, ModelPromoted.
- Risk: RiskCheckRequested, RiskCheckPassed, RiskCheckRejected, EmergencyStopActivated.
- Execution: ExecutionAuthorization, OrderSubmitRequested, OrderAcknowledged, OrderRejected, OrderPartiallyFilled, OrderFilled, OrderCancelRequested, OrderCancelled, OrderUnknown.
- Account: BalanceUpdated, PositionUpdated, ReconciliationStarted, ReconciliationCompleted, ReconciliationFailed.
- Operations: EngineStarted, EngineStopped, AdapterConnected, AdapterDisconnected, RecoveryStarted, RecoveryCompleted, HealthDegraded.

SignalProposal is not an order. It may contain instrument, side, confidence, expected horizon, proposed quantity/weight, stop/target proposal, model ID and feature timestamp. Risk Manager returns either a rejection with reason codes or a bounded authorization. Execution accepts only the authorization, never a raw ML signal.

## 8. Event flow

1. Exchange public stream / REST backfill emits market events.
2. Market Data validates freshness, sequence and quality; invalid data marks the feed unhealthy.
3. Feature pipeline builds an immutable feature snapshot; C++ batch processing is optional.
4. ML/strategy emits SignalProposal with model version and source timestamps.
5. Risk Manager evaluates global and per-instrument limits using current reconciled account state.
6. Execution Coordinator creates an idempotent client order ID and sends the venue-specific Demo order.
7. Adapter emits acknowledgements and fill/cancel/reject events.
8. Portfolio updates from venue-confirmed events; reconciliation periodically compares local state to exchange state.
9. Audit log stores every transition and decision.

## 9. Reliability and safety invariants

- Demo-only credentials and endpoints; no Live credentials accepted by the execution configuration.
- Withdrawals/transfers are not part of any adapter interface.
- Risk gate is mandatory, independent, and fail-closed.
- ML cannot change risk limits or call the exchange.
- Unknown order outcome triggers exchange query and reconciliation, not blind retry.
- No new orders after reconnect until balances, positions and open orders reconcile.
- Emergency stop blocks new entries and follows a separately tested policy for existing orders/positions.
- Conditional stop-loss/take-profit are exchange-native where supported; unsupported capabilities are rejected, never simulated as equivalent protection.
- One canonical owner for order/position state; all changes are auditable.
- No claim of production readiness based only on unit tests; require contract tests against exchange Demo environments and recovery/fault-injection tests.

## 10. Implementation sequence

1. Architecture/contracts and dependency/license inventory.
2. Stable domain event schemas and adapter protocol; keep current public CCXT data adapter.
3. Exchange capability discovery and read-only Demo connectivity checks for Bybit, Binance and OKX.
4. Python Engine lifecycle, persistence and reconciliation in read-only mode.
5. C++ pybind11 skeleton and benchmarked feature-processing primitives; no order execution in C++.
6. Independent risk gate with unit, property and fault-injection tests.
7. Demo execution adapter for one exchange, then expand only after contract tests.
8. ML training, walk-forward validation, model registry and gated promotion.
9. Multi-venue operation, recovery drills and UI control integration.

Each phase must be independently testable. Do not merge a phase that silently enables execution or changes the live/demo boundary.
