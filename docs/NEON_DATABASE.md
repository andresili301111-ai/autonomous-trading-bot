# Neon PostgreSQL for the Python Engine

## Provisioned database

The Neon project `trading-engine-db` is in the Frankfurt region on the Free plan.
It contains database `trading_engine` on the default `main` branch.

The engine schema is provisioned and checked against `src/autotrader/persistence/models.py`:
`engine_events`, `orders`, `fills`, `positions`, `engine_runtime_state`, and `alembic_version`.
The Alembic revision is stamped as `0001_initial_engine_schema`. No exchange credentials or user data were copied into this database.

## Environment variables

Do not commit real connection strings. Store them only in the Python runtime host's encrypted environment/secret settings.

- `DATABASE_URL`: Neon pooled PostgreSQL connection string (hostname includes `-pooler`). The Python runtime reads this value.
- `MIGRATION_DATABASE_URL`: Neon direct PostgreSQL connection string (hostname without `-pooler`). Alembic uses this value for schema migrations and falls back to `DATABASE_URL` when it is absent.
- `ENGINE_API_TOKEN`: random secret of at least 32 characters.
- `TRADING_MODE=demo`.
- `ENGINE_MONITOR_INTERVAL_SECONDS=600`.
- `BYBIT_DEMO_API_KEY` and `BYBIT_DEMO_API_SECRET`: optional Demo-only credentials; never use Live credentials.

Both connection strings use standard PostgreSQL protocol and SQLAlchemy's `psycopg` driver. The runtime normalizes `postgresql://` to `postgresql+psycopg://`.

## Important limitations

Neon is the database, not the Python process host. This repository still needs a supported host to run FastAPI continuously and keep its secrets private. A Neon connection is not yet configured in any running service.

The current hosted runtime is a recovery foundation only. It deliberately keeps `trading_enabled=false` and enters `SAFETY_HOLD` while Bybit history reconciliation is incomplete. It does not yet start website-configured strategies or expose order placement.

Keep Cloudflare D1 and Durable Objects unchanged for the existing website/authentication functions until a separate migration is designed and verified. Do not delete either D1 database as part of this Neon setup.
