#!/bin/sh
set -eu

ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)"
cd "$ROOT_DIR"
PID_FILE=".local/runtime.pid"

if [ ! -f "$PID_FILE" ]; then
  echo "No runtime PID file found."
  exit 0
fi

ENGINE_PID="$(cat "$PID_FILE" 2>/dev/null || true)"
if [ -z "$ENGINE_PID" ] || ! kill -0 "$ENGINE_PID" 2>/dev/null || ! ps -p "$ENGINE_PID" -o command= | grep -F "autotrader.runtime.app:app" >/dev/null 2>&1; then
  rm -f "$PID_FILE"
  echo "Removed stale PID file; no matching runtime process was found."
  exit 0
fi

kill -TERM "$ENGINE_PID"
ATTEMPT=0
while [ "$ATTEMPT" -lt 15 ]; do
  if ! kill -0 "$ENGINE_PID" 2>/dev/null; then
    rm -f "$PID_FILE"
    echo "Runtime stopped."
    exit 0
  fi
  ATTEMPT=$((ATTEMPT + 1))
  sleep 1
done

echo "Runtime did not stop within 15 seconds. PID $ENGINE_PID remains; no force-kill was sent." >&2
exit 1
