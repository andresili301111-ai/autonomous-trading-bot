# Research Log

## 2026-12-26 — CI lint repair and engine-boundary review

Scope: inspect current Python CI failures and re-check upstream trading-engine patterns before the next implementation step. This review does not authorize broker connectivity or a strategy change.

### 1. NautilusTrader
- Repository: https://github.com/nautechsystems/nautilus_trader
- Reviewed: official architecture and overview documentation.
- Concrete mechanism retained: event-driven architecture with explicit domain types, message bus, risk engine, portfolio state, persistence boundaries, and separate backtest/sandbox/live contexts sharing a common kernel.
- Not copied: its Rust-native runtime, complete execution stack, or venue adapters. Integrating those wholesale would add substantial complexity and would bypass our current engine-neutral contracts.
- Use in this project: design reference for a future adapter boundary and for keeping simulation separate from paper/live environments.

### 2. VeighNa (vn.py)
- Repository: https://github.com/vnpy/vnpy
- Reviewed: official English README and installation/run guidance.
- Concrete mechanism retained: event engine + main engine composition; gateways and applications are registered explicitly; headless scripts are supported; storage backends are selected according to deployment needs (SQLite for lightweight use, with other database options).
- Not copied: desktop GUI, exchange-specific CTP gateway, or bundled app set. Those are not required for the current Python research core, and each gateway requires its own license/permission review.
- Use in this project: reference for later transport/gateway registration and persistence selection, after the strategy and deployment requirements are confirmed.

### 3. QuantConnect LEAN
- Repository: https://github.com/QuantConnect/Lean
- Reviewed: official repository overview and CLI workflow.
- Concrete mechanism retained: modular, pluggable engine components and a workflow that separates project creation, research, local backtesting, optimization, and live deployment.
- Not copied: the full C# engine, cloud execution model, or live-deployment features. Reproducing them now would be premature and would obscure the small Python core.
- Use in this project: reference for keeping research/backtesting/deployment as distinct lifecycle stages and for optional integration rather than copying the whole platform.

### CI repair findings
- GitHub Actions on commit `091711581221e408efc1ae976f3f5992360eea0d` failed in Ruff with five style findings: import ordering in three modules and integer-valued Decimal constructor expressions in two modules.
- The fix is limited to formatting/import order and equivalent Decimal construction. No strategy rules, fill behavior, or trading permissions are changed.
- Verification status: the previous run is confirmed failed; new CI runs for the repair commits were queued/in progress at the time of this log. The repair is **not verified** until the latest head commit has green CI.
