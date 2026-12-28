#!/bin/sh
set -eu

ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)"
cd "$ROOT_DIR"

PYTHON="$ROOT_DIR/.venv/bin/python"
if [ ! -x "$PYTHON" ]; then
  echo "Runtime is not installed. Run scripts/mac/setup.sh first." >&2
  exit 1
fi
if [ ! -f .env ]; then
  echo "Missing .env. Copy .env.example to .env and configure Neon first." >&2
  exit 1
fi

# Validate Demo-only settings and load .env without printing credentials.
"$PYTHON" -c 'import os; from autotrader.runtime.settings import RuntimeSettings; RuntimeSettings.from_env(); assert os.environ.get("MIGRATION_DATABASE_URL"), "MIGRATION_DATABASE_URL is required"'

# Refuse startup if the cloud-produced market snapshot is missing, stale, or unreadable.
mkdir -p .local
chmod 700 .local
echo "Downloading and validating the latest market universe from Backblaze B2..."
"$PYTHON" scripts/download_market_universe.py
chmod 600 .local/market-universe/latest.json
PID_FILE=".local/runtime.pid"
LOG_FILE=".local/runtime.log"
PORT="${ENGINE_PORT:-8000}"

if [ -f "$PID_FILE" ]; then
  OLD_PID="$(cat "$PID_FILE" 2>/dev/null || true)"
  if [ -n "$OLD_PID" ] && kill -0 "$OLD_PID" 2>/dev/null && ps -p "$OLD_PID" -o command= | grep -F "autotrader.runtime.app:app" >/dev/null 2>&1; then
    echo "Runtime already appears to be running (PID $OLD_PID)."
    exit 0
  fi
  rm -f "$PID_FILE"
fi

echo "Applying pending Alembic migrations to Neon (no schema reset)..."
"$PYTHON" -m alembic upgrade head

echo "Starting one local Demo recovery process on 127.0.0.1:$PORT..."
nohup "$PYTHON" -m uvicorn autotrader.runtime.app:app \
  --host 127.0.0.1 --port "$PORT" --workers 1 --no-access-log \
  >> "$LOG_FILE" 2>&1 &
ENGINE_PID=$!
echo "$ENGINE_PID" > "$PID_FILE"
chmod 600 "$PID_FILE" "$LOG_FILE"

ATTEMPT=0
while [ "$ATTEMPT" -lt 20 ]; do
  if ! kill -0 "$ENGINE_PID" 2>/dev/null; then
    rm -f "$PID_FILE"
    echo "Runtime exited during startup. Recent log output:" >&2
    tail -n 40 "$LOG_FILE" >&2 || true
    exit 1
  fi
  if curl --silent --fail "http://127.0.0.1:$PORT/healthz" >/dev/null; then
    echo "Runtime is responding. Autonomous Demo trading starts only when recovery state is READY and trading_enabled is true."
    echo "Log: $ROOT_DIR/$LOG_FILE"
    exit 0
  fi
  ATTEMPT=$((ATTEMPT + 1))
  sleep 1
done

echo "Runtime process is running but health check did not pass within 20 seconds." >&2
echo "Recent log output:" >&2
tail -n 40 "$LOG_FILE" >&2 || true
exit 1
