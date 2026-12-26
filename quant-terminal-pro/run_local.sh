#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

PYTHON_BIN="${PYTHON_BIN:-python3}"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "Python 3 is required. Install Python 3.10 or newer, then retry." >&2
  exit 1
fi

"$PYTHON_BIN" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else "Python 3.10+ is required")'

if [[ ! -x "venv/bin/python" ]]; then
  "$PYTHON_BIN" -m venv venv
fi

./venv/bin/python -m pip install --upgrade pip
./venv/bin/python -m pip install -r requirements.txt -r requirements-visualizer.txt

export QTP_HOST="127.0.0.1"
export QTP_PORT="${QTP_PORT:-8050}"

echo
echo "Quantum Terminal Pro is starting locally."
echo "Open: http://127.0.0.1:${QTP_PORT}"
echo "Stop it with Ctrl+C. This server is not exposed to your network."
echo

exec ./venv/bin/python app.py
