# Local Python Runtime on Intel Mac + Neon

## Target machine and scope

This profile targets the Intel MacBook Air (x86_64) running macOS Monterey 12.7 with 8 GB RAM.

- Python 3.12, 64-bit, in an isolated `.venv`.
- One Uvicorn worker and one Python process.
- Neon PostgreSQL is the only persistent database; no local PostgreSQL, Redis, Docker, or database container.
- Install only `.[server]`; do not install research, native/C++, or ML extras on this 8 GB machine.
- Runtime binds to `127.0.0.1` by default and is intended for local testing, not direct public access.
- `TRADING_MODE=demo` is enforced. This runtime has no strategy supervisor or order-placement API and always reports `trading_enabled=false`.

Python 3.12 is chosen as a conservative dependency target for Monterey. This project does not require the newer Python versions used by some larger trading frameworks.

## Install

From the repository root:

```sh
sh scripts/mac/setup.sh
```

The script creates `.venv`, installs the server-only dependencies without pip's download cache, and creates a private `.env` file from `.env.example` if one does not already exist. It never overwrites an existing `.env`.

Edit `.env` locally. Never paste connection strings or API credentials into chat, commit them, or put them in a GitHub file.

Required values:

- `DATABASE_URL`: Neon pooled PostgreSQL URL (hostname contains `-pooler`).
- `MIGRATION_DATABASE_URL`: Neon direct PostgreSQL URL (hostname does not contain `-pooler`).
- `ENGINE_API_TOKEN`: random secret, at least 32 characters.
- `TRADING_MODE=demo`.
- `ENGINE_MONITOR_INTERVAL_SECONDS=600`.

Leave both Bybit Demo credential fields empty for the first database/runtime check. If later configured, use Demo-only credentials with no withdrawal permission. The current recovery adapter is Bybit Demo Spot only.

## Backblaze B2 object storage

B2 is an optional object store for archived market-data files and future ML model artifacts. Neon remains the transactional database for orders, fills, positions, events, and runtime state. B2 is not used as a database and the runtime does not upload trading data automatically.

The Python storage adapter uses B2's S3-compatible endpoint. The local ignored `.env` may contain:

- `B2_ENDPOINT=https://s3.us-east-005.backblazeb2.com`
- `B2_BUCKET=autonomous-trading-data`
- `B2_KEY_ID`: Application Key ID.
- `B2_APPLICATION_KEY`: Application Key secret.

The same-named GitHub Actions Repository Secrets are available only to GitHub Actions; they are not automatically copied to the Mac. Add the values to the local `.env` on the Mac as well. Never commit that file. Keep the B2 bucket private and scope the Application Key to this bucket where possible.

A manual GitHub Actions workflow can perform a temporary upload/read/delete smoke test. It is not run automatically on every push or pull request. The application adapter itself performs no network request until a storage method is called.

## Start and stop

```sh
sh scripts/mac/start.sh
sh scripts/mac/stop.sh
```

The start script validates configuration, applies only pending Alembic migrations, and launches one worker on localhost port 8000 (override with `ENGINE_PORT`). It does not reset, drop, or recreate the Neon database. Logs and the PID file are stored under `.local/`, which must remain untracked.

Check liveness at `http://127.0.0.1:8000/healthz`. The health endpoint only proves the process and database can respond. It does not mean recovery is complete or that trading is enabled. Authenticated `/v1/status` is the authoritative runtime state endpoint.

## Mac resource limits

This is a constrained test/runtime profile, not a promise of full-time execution across all exchanges and pairs.

- Keep only one runtime process and one worker.
- Do not run training, backtests, broad market scans, or multiple exchange streams alongside the runtime.
- No ML package or training job is installed by this profile. Periodic model training is a later, separate job and must not run concurrently with the live runtime on this 8 GB machine.
- Keep the Mac connected to power, ventilated, and awake while testing. macOS can sleep, close network connections, or stop the process when the machine is shut down; Neon remains online but the Python engine does not.
- Monitor Activity Monitor's Memory Pressure. Stop optional workloads if pressure turns yellow/red or swap grows rapidly.

## Database safety

The existing Neon project `trading-engine-db`, database `trading_engine`, and its current schema are reused. The runtime uses the pooled URL; Alembic uses the direct URL. The migration command is `alembic upgrade head`, not `create_all` and not a destructive reset.

Do not create a second Neon project/database for this Mac profile. Do not change or remove the existing Cloudflare D1/Durable Objects data stores.

## Verification gates

Before treating this setup as operational:

1. Confirm `alembic current` reports the expected migration revision.
2. Start the process and confirm `/healthz` responds.
3. Confirm `/v1/status` reports Demo mode and `trading_enabled=false`.
4. Restart the process and confirm the stored runtime state is read from Neon.
5. Run the test suite and a controlled 24-hour stability test while monitoring memory and network interruptions.

No 24-hour test is claimed by this document. The runtime is a recovery/health foundation only: strategy execution, complete venue history reconciliation, and autonomous order management are not implemented here.
