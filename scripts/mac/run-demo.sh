#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: python3 is required. Install Python 3.11 or newer first." >&2
  exit 1
fi

PYTHON_VERSION="$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
if ! python3 -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)'; then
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

.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -e ".[server]"

echo "Starting Bybit Demo Spot runtime on http://127.0.0.1:8765"
exec .venv/bin/python -m uvicorn autotrader.runtime.app:app --host 127.0.0.1 --port 8765 --log-level info
