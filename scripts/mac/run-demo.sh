#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: python3 is required. Install Python 3.11 or newer first." >&2
  exit 1
fi

if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
  PYTHON_VERSION="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
  echo "ERROR: Python 3.11+ is required; found $PYTHON_VERSION." >&2
  exit 1
fi

if [[ ! -f .env ]]; then
  echo "ERROR: .env is missing. Copy .env.example to .env and configure Neon, B2 and Bybit Demo credentials." >&2
  exit 1
fi

if [[ ! -d .venv ]]; then
  python3 -m venv .venv
fi

VENV_PYTHON=".venv/bin/python"
if [[ ! -x "$VENV_PYTHON" ]]; then
  echo "ERROR: .venv exists but has no usable Python interpreter. Remove/recreate .venv with Python 3.11+." >&2
  exit 1
fi

if ! "$VENV_PYTHON" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
  VENV_VERSION="$("$VENV_PYTHON" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
  echo "ERROR: Existing .venv uses Python $VENV_VERSION; Python 3.11+ is required. Recreate .venv with: rm -rf .venv && python3 -m venv .venv" >&2
  exit 1
fi

"$VENV_PYTHON" -m pip install --upgrade pip
"$VENV_PYTHON" -m pip install -e ".[server]"

# Load and validate all local configuration before touching the database or exchange.
"$VENV_PYTHON" - <<'PY'
import os
from autotrader.runtime.settings import RuntimeSettings
from autotrader.storage.b2 import B2ObjectStore

settings = RuntimeSettings.from_env()
if not settings.demo_trading_enabled:
    raise SystemExit("ERROR: DEMO_TRADING_ENABLED must be true for the trading runner.")
if not settings.bybit_demo_api_key or not settings.bybit_demo_api_secret:
    raise SystemExit("ERROR: BYBIT_DEMO_API_KEY and BYBIT_DEMO_API_SECRET are required.")
if not os.environ.get("MIGRATION_DATABASE_URL", "").strip():
    raise SystemExit("ERROR: MIGRATION_DATABASE_URL is required; use the direct Neon connection URL.")
B2ObjectStore.from_env()
print("Configuration validated: Demo-only mode, Bybit credentials present, Neon and B2 configured.")
PY

echo "Applying pending Neon database migrations..."
"$VENV_PYTHON" -m alembic upgrade head

echo "Starting Bybit Demo Spot runtime on http://127.0.0.1:8765"
echo "The process stays in this terminal. Press Ctrl+C to stop it."
exec "$VENV_PYTHON" -m uvicorn autotrader.runtime.app:app --host 127.0.0.1 --port 8765 --workers 1 --no-access-log --log-level info
