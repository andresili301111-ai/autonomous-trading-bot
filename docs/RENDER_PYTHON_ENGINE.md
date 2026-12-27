# Hosted Python Engine Runtime (Render)

## What this increment provides

- A single-process FastAPI host with authenticated status and reconciliation endpoints.
- Startup recovery on every process start and a periodic read-only Demo reconciliation cycle (default 10 minutes).
- PostgreSQL-backed runtime state plus the existing durable events, orders, fills and positions tables.
- Public process/database health endpoint at /healthz and a stricter /readyz endpoint.
- Bybit Demo credentials are read from environment variables only; they are never written to the database or logs.
- Live mode is rejected by configuration. No order-placement endpoint is exposed by this runtime increment.

This increment is the persistent host and recovery foundation, not yet a per-bot strategy supervisor. It does not instantiate TradingPipeline or launch a configured strategy loop, and it does not yet load bot configurations from the website. Those integrations must be completed before the service can operate a strategy autonomously.

## Critical safety behavior

The existing CCXT reconciliation contract explicitly reports complete=false and history_complete=false: bounded recent fills and current positions do not prove complete historical execution coverage. This runtime preserves that contract. It records the venue snapshot, enters SAFETY_HOLD, and keeps trading_enabled=false. It does not resume a strategy or submit an order after a restart. This is intentional until venue-specific cursor pagination, unresolved-order matching, fill deduplication, and a complete Bybit Demo restart test prove that no execution was missed.

The runtime endpoint being healthy means the API and database are reachable. It does not mean the trading engine is ready. /readyz returns HTTP 503 unless complete reconciliation has explicitly been proven.

## Render deployment

render.yaml defines a Frankfurt web service and a managed PostgreSQL database. Both use paid plans because Render Free does not provide an always-on background process and its free PostgreSQL database is temporary. Do not approve the Blueprint or create these resources unless the user has reviewed and accepted current Render pricing in the Dashboard.

After provisioning, set BYBIT_DEMO_API_KEY and BYBIT_DEMO_API_SECRET in the Render service's secret environment variables. Use a Bybit Demo key with read-only permissions for this initial connection/recovery check. Never use a Live key and never paste credentials into chat or GitHub.

The service starts with Alembic migrations, then Uvicorn. Render restarts the process after a crash or deployment; the lifespan handler reconnects to PostgreSQL and performs recovery before the service can report readiness.

## API

- GET /healthz: process and PostgreSQL liveness; intended for Render's health check.
- GET /readyz: only succeeds when recovery is complete; currently expected to remain 503 until full venue history reconciliation is implemented and verified.
- GET /v1/status: authenticated status (Authorization: Bearer ENGINE_API_TOKEN).
- POST /v1/reconcile: authenticated manual read-only recovery check.

There is intentionally no order placement, trading-enable, or Live-mode API in this increment.

## Demo acceptance gate

1. Configure a Bybit Demo API key in Render secrets (read-only for the first check).
2. Confirm /v1/status reports the Bybit Demo snapshot and SAFETY_HOLD while history coverage is incomplete.
3. Force a Render restart and confirm startup recovery runs again without a manual Start action.
4. Verify database state and event/order/fill/position records remain after restart.
5. Do not enable unattended trading until a later increment implements and tests complete order/fill pagination and reconciliation against the official Bybit Demo account.
