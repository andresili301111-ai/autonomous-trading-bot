# Runtime implementation status

This document distinguishes implemented code from venue-verified behavior. No credentialed exchange contract test has been run by CI.

## Durable state and independent risk foundation

The durable event store and relational schema in this increment provide SQLAlchemy persistence for events, orders, fills and positions. Position identity includes venue, account, instrument and side so hedge-mode long and short legs do not overwrite each other. The event append operation is idempotent by event UUID. SQLite is suitable for local development; production deployments should use PostgreSQL and schema migrations before stateful operation.

The portfolio risk policy is independent of strategy/ML objects and fails closed on non-Demo mode, emergency stop, disabled trading, stale market data, stale account-state snapshots, instrument mismatches, invalid account values, daily loss/drawdown thresholds, leverage, order/position/portfolio notional, open-position count and available margin. New long proposals carry their own stop-loss price through the Demo authorization so risk is not calculated from an unrelated account snapshot value. This does not yet prove that a venue adapter registers or enforces the protective stop order. The current policy is deliberately conservative: sell proposals can only reduce an existing long position. It is not yet a complete derivatives margin model and must not be represented as one.

## Remaining operational work (not complete)

- Persist order/fill/position snapshots transactionally from venue events and add Alembic migrations.
- Build and verify authenticated Demo adapters for Bybit, Binance and OKX against actual account credentials and official Demo environments. Unit tests with mocks are not exchange contract tests.
- Implement exchange reconciliation and restart recovery with explicit unknown-order resolution before any new order is allowed.
- Implement a full ML training, walk-forward validation, model registry, signed artifact and controlled promotion/degradation workflow. The existing ML contracts are not that infrastructure.
- Run a persistent Python Engine service with authenticated API, lifecycle management and durable database. The current Cloudflare Worker is an edge gateway and cannot host the long-running Python process.
- Connect the web interface to that service through a private authenticated backend route and verify end-to-end status and control flows.

Trading remains disabled until all required controls, persistent reconciliation, Demo venue contract tests and deployment checks are complete. No live trading mode or live credential path is provided.


## Hosted runtime increment

A FastAPI runtime, authenticated status/reconciliation endpoints, PostgreSQL runtime-state persistence, Alembic initial schema migration, Render Blueprint and periodic Bybit Demo read-only recovery check have been added. This is an operational host and recovery foundation, not a declaration of trading readiness. The current Bybit/CCXT reconciliation report remains incomplete by design, so startup keeps new trading disabled until full venue history coverage is implemented and verified. The hosted service does not yet instantiate TradingPipeline or launch a configured per-bot strategy loop, and website bot-configuration integration remains outstanding.
