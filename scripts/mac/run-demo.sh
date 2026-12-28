#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "ERROR: this runner is intended for macOS." >&2
  exit 1
fi

if [[ "$(uname -m)" != "x86_64" ]]; then
  echo "ERROR: this runtime profile targets Intel Macs (x86_64)." >&2
  exit 1
fi

if [[ ! -f .env ]]; then
  cp .env.example .env
  chmod 600 .env
  echo "Created .env. Fill in Neon, Backblaze B2, ENGINE_API_TOKEN and Bybit Demo credentials, then run this command again."
  exit 1
fi

if [[ ! -x .venv/bin/python ]]; then
  bash scripts/mac/setup.sh
fi

PYTHON="$ROOT/.venv/bin/python"

# The supported Intel Mac runtime is pinned to Python 3.12 by setup.sh.
if ! "$PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 12) else 1)'; then
  VENV_VERSION="$("$PYTHON" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
  echo "ERROR: .venv uses Python $VENV_VERSION; this runtime requires Python 3.12. Recreate it with: rm -rf .venv && python3.12 -m venv .venv && bash scripts/mac/setup.sh" >&2
  exit 1
fi

chmod 600 .env

# Validate all required secrets and Demo-only configuration without printing values.
"$PYTHON" - <<'PY'
import os
from autotrader.runtime.settings import RuntimeSettings
from autotrader.storage.b2 import B2ObjectStore

settings = RuntimeSettings.from_env()
if not settings.demo_trading_enabled:
    raise SystemExit("DEMO_TRADING_ENABLED must be true for the trading runner.")
if not settings.bybit_demo_api_key or not settings.bybit_demo_api_secret:
    raise SystemExit("BYBIT_DEMO_API_KEY and BYBIT_DEMO_API_SECRET are required.")
if not os.environ.get("MIGRATION_DATABASE_URL", "").strip():
    raise SystemExit("MIGRATION_DATABASE_URL is required.")
B2ObjectStore.from_env()
PY

mkdir -p .local
chmod 700 .local
echo "Downloading and validating the latest Backblaze B2 market-universe snapshot..."
"$PYTHON" scripts/download_market_universe.py
chmod 600 .local/market-universe/latest.json

echo "Applying pending Neon migrations (no schema reset)..."
"$PYTHON" -m alembic upgrade head

PORT="${ENGINE_PORT:-8765}"
echo "Starting Bybit Demo Spot runtime on http://127.0.0.1:$PORT"
echo "The process stays in the foreground. Keep this Mac awake and leave this process running."
exec "$PYTHON" -m uvicorn autotrader.runtime.app:app \
  --host 127.0.0.1 --port "$PORT" --workers 1 --no-access-log --log-level info
