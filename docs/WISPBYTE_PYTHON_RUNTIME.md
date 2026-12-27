# Wispbyte Python Runtime deployment

This directory contains the startup preflight for the existing Demo-only FastAPI
runtime in `src/autotrader/runtime`. It does not create a second engine.

## Wispbyte startup command

Set the Startup Command to:

```sh
python -m pip install --no-cache-dir -e ".[server]" && sh .wispbyte/deploy.sh && exec uvicorn autotrader.runtime.app:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
```

Install dependencies before running the script: the script invokes Alembic to
apply the database migrations. Keep one Uvicorn worker because the runtime owns
one in-process recovery monitor and a single durable runtime state.

## Wispbyte repository fields

- Git Repo Address: `https://github.com/andresili301111-ai/autonomous-trading-bot.git`
- Git Branch: `feat/wispbyte-runtime-host` until this branch is merged into main.
- Auto Update: enabled, if Wispbyte is configured to redeploy this selected branch.
- Requirements file: blank (dependencies are installed from the `server` extra).
- App py file: blank (the custom Startup Command starts Uvicorn).
- Extra Packages: blank.
- Docker image: leave the platform-provided image unchanged; it is not an editable field in the current panel.

## Required Wispbyte environment variables

Set these in the server's environment/secret settings, not in Git:

- `DATABASE_URL`: Neon pooled PostgreSQL connection URL, with SSL enabled.
- `MIGRATION_DATABASE_URL`: Neon direct PostgreSQL connection URL (no pooler), with SSL enabled.
- `ENGINE_API_TOKEN`: random secret of at least 32 characters for authenticated API access.
- `TRADING_MODE`: exactly `demo`.
- `ENGINE_MONITOR_INTERVAL_SECONDS`: `600` (allowed range: 540–840 seconds).
- `BYBIT_DEMO_API_KEY` and `BYBIT_DEMO_API_SECRET`: optional pair of Bybit Demo credentials. Leave both empty until configured. Never use Live credentials.

The application requires a persistent PostgreSQL database. Do not substitute
SQLite or an ephemeral local file for the production runtime database.

## What this deployment currently does

- Starts the authenticated FastAPI host.
- Runs Alembic migrations.
- On process startup, attempts read-only Bybit Demo recovery if Demo credentials
  are configured; otherwise it waits for credentials.
- Repeats read-only reconciliation on the configured interval.
- Keeps `trading_enabled=false` and exposes no order-placement endpoint.

This is a persistent host/recovery foundation, not yet an autonomous strategy
supervisor. It does not start a strategy loop or place Demo orders. A healthy
`/healthz` response proves only that the process and database are reachable;
it does not mean trading is ready.

## Health endpoints

- `/healthz`: process/database liveness.
- `/readyz`: returns ready only after complete recovery; expected to remain
  unavailable while the exchange adapter reports incomplete historical coverage.
- `/v1/status`: requires `Authorization: Bearer ENGINE_API_TOKEN`.
- `POST /v1/reconcile`: authenticated, read-only reconciliation request.
