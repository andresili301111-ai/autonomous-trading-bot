# Open-source component audit

**Status:** research inventory; no third-party source code copied or dependencies installed.  
**Target architecture:** Python Engine + C++ Core (pybind11), Cloudflare Worker as web/API edge. Demo-only execution remains a hard boundary.

## Selection rules

1. Prefer maintained libraries with permissive licenses (MIT, BSD, Apache-2.0) for components that may ship inside a commercial product.
2. Inspect the exact module and its transitive dependencies; a repository-level license is necessary but not sufficient for a clean integration.
3. Prefer library-level integration over importing a full trading application.
4. Keep exchange capabilities explicit per venue, market, account mode and endpoint. Never infer Demo support from the existence of a connector.
5. Do not let an upstream strategy framework bypass our independent risk gate or exchange reconciliation.

## Candidate inventory and decisions

| Area | Project | License / health observed | Decision |
|---|---|---|---|
| Exchange API abstraction | [CCXT](https://github.com/ccxt/ccxt) | MIT; active; Python implementation and unified REST/WS exchange API. Already used by the repo's public market-data adapter. | **Primary integration candidate.** Continue with CCXT for unified market metadata, public/private REST and WebSocket where supported. Add per-exchange capability tests and Demo endpoint validation; do not assume every exchange method is unified or supported. |
| Exchange connector reference | [Hummingbot](https://github.com/hummingbot/hummingbot) | Apache-2.0; active. Has dedicated Bybit, Binance and OKX spot/perpetual connector modules. | **Reference / selective extraction candidate.** Strong source for order lifecycle, client order IDs, private streams, reconnect and reconciliation patterns. Connector code depends on Hummingbot's internal base classes, order tracker, web utilities and configuration; not drop-in modules. Audit each connector and its tests before any extraction. |
| Trading framework reference | [Freqtrade](https://github.com/freqtrade/freqtrade) | GPL-3.0; active. Includes backtesting, hyperopt and FreqAI. | **Do not copy or link into our distributed product without a separate license decision.** Use documentation and high-level ideas only. GPL-3.0 obligations may be incompatible with a closed/commercial distribution depending on how it is combined and shipped. |
| Event-driven trading engine reference | [NautilusTrader](https://github.com/nautechsystems/nautilus_trader) | LGPL-3.0; active; Rust-native core with Python interfaces. | **Architecture reference only for now.** Excellent event-driven concepts, but it is a Rust core, not the requested C++ core; introducing it would duplicate runtime and language boundaries. Revisit only if a measured need justifies a Rust subsystem. |
| Vectorized research/backtesting | [vectorbt](https://github.com/polakowo/vectorbt) | Apache-2.0 plus Commons Clause in the inspected LICENSE.md; repository metadata does not express this nuance. | **Reject for product integration.** Commons Clause restricts selling the software or a product/service whose value derives substantially from it. Do not install/copy it into a commercial trading product without an appropriate separate license. |
| ML experiment/model lifecycle | [MLflow](https://github.com/mlflow/mlflow) | Apache-2.0; active; native LightGBM and scikit-learn model flavors. | **Adopt as a later integration candidate.** Use for experiment tracking, model artifacts, model versioning and reproducible evaluation. It is not required for the first minimal Demo runtime; a self-hosted server also needs persistent storage and operational setup. |
| Tabular ML | [LightGBM](https://github.com/lightgbm-org/LightGBM) | MIT; active; C++ implementation with Python API and platform wheels. | **Primary initial model candidate.** Fits tabular market/technical features and resource-conscious CPU inference. Model quality still requires chronological validation, leakage controls and independent promotion gates. |
| Hyperparameter search | [Optuna](https://github.com/optuna/optuna) | MIT; active. | **Candidate for offline research only.** Run bounded, walk-forward optimization offline; never let optimizer modify risk limits or tune against the final holdout set. |
| Python/C++ boundary | [pybind11](https://github.com/pybind/pybind11) | BSD-style 3-clause license in inspected LICENSE; active. | **Primary binding choice** for the planned C++ library. Keep the interface small and benchmark before moving work out of Python. |
| Database ORM | [SQLAlchemy](https://github.com/sqlalchemy/sqlalchemy) | MIT; active. | **Primary persistence library candidate** for relational storage and transactions. |
| Schema migrations | [Alembic](https://github.com/sqlalchemy/alembic) | MIT; active. | **Pair with SQLAlchemy** for versioned database migrations. |
| C++ concurrent queue | [moodycamel::ConcurrentQueue](https://github.com/cameron314/concurrentqueue) | BSD-style; established project. | **Optional, not yet adopted.** Consider only if profiling shows queue contention in the native event path; explicitly test ordering, backpressure and shutdown semantics. |

## Exchange connector findings

The Hummingbot repository currently has separate source directories for:
- Spot: `hummingbot/connector/exchange/bybit`, `binance`, `okx`.
- Perpetual: `hummingbot/connector/derivative/bybit_perpetual`, `binance_perpetual`, `okx_perpetual`.

The inspected Bybit constants explicitly contain testnet REST and WebSocket URLs for spot and perpetual. Bybit connector code uses exchange client order IDs and has distinct public/private stream implementations.

The inspected Binance and OKX source modules also contain dedicated order mapping, client order ID and WebSocket/user-stream handling. However, the inspected Binance spot constants do not establish Demo availability by themselves. OKX's connector has region-specific REST/WebSocket subdomain selection (including EEA/US variants), which is a useful design reference but is not proof of account eligibility or API access from a user's jurisdiction.

**Important:** this source audit is not a live connectivity test. No API credentials were used. Before enabling any venue:
1. Check current official venue documentation and region/account eligibility.
2. Verify Demo/testnet endpoints independently for the exact market and account mode.
3. Test public market data, authenticated read-only account state, order placement/cancel and conditional orders on Demo only.
4. Verify exchange-side SL/TP behavior, partial fills, precision, min-notional, leverage and position mode.
5. Record a capability matrix and reject unsupported order types rather than silently translating them.

## Proposed dependency plan

### First implementation wave
- Keep the existing CCXT public data adapter and strengthen its contract tests.
- Add a small exchange capability registry and endpoint configuration; no new trading framework.
- Use SQLAlchemy + Alembic for durable state when the engine persistence layer is implemented.
- Use LightGBM + scikit-learn for the first offline ML experiment; do not enable autonomous model promotion yet.
- Use pybind11 for a minimal C++ extension only after Python contracts and benchmarks exist.

### Later, when operationally justified
- MLflow for experiment tracking and model registry.
- Optuna for bounded offline hyperparameter search.
- Hummingbot connector patterns selectively where CCXT lacks required exchange-specific behavior or where its abstraction does not expose a necessary endpoint.
- A native queue only after profiling demonstrates a bottleneck.

## Explicit non-adoptions

- No whole Hummingbot or Freqtrade application import.
- No vectorbt integration under the inspected Commons Clause license.
- No NautilusTrader runtime mixed into the initial Python + C++ architecture.
- No simulated fills presented as Demo execution.
- No live API keys, withdrawals or live order routing.
- No exchange connector is considered production-ready solely because upstream code exists.

## Source repositories

- https://github.com/ccxt/ccxt
- https://github.com/hummingbot/hummingbot
- https://github.com/freqtrade/freqtrade
- https://github.com/nautechsystems/nautilus_trader
- https://github.com/polakowo/vectorbt
- https://github.com/mlflow/mlflow
- https://github.com/lightgbm-org/LightGBM
- https://github.com/optuna/optuna
- https://github.com/pybind/pybind11
- https://github.com/sqlalchemy/sqlalchemy
- https://github.com/sqlalchemy/alembic
- https://github.com/cameron314/concurrentqueue
