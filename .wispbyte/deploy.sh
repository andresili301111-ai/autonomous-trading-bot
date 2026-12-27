#!/bin/sh
# Wispbyte startup preflight and database migration for the Demo-only runtime.
set -eu

: "${DATABASE_URL:?DATABASE_URL is required (Neon pooled PostgreSQL URL)}"
: "${MIGRATION_DATABASE_URL:?MIGRATION_DATABASE_URL is required (Neon direct connection URL)}"
: "${ENGINE_API_TOKEN:?ENGINE_API_TOKEN is required}"

if [ "${#ENGINE_API_TOKEN}" -lt 32 ]; then
  echo "ENGINE_API_TOKEN must contain at least 32 characters" >&2
  exit 1
fi

TRADING_MODE="${TRADING_MODE:-demo}"
if [ "$TRADING_MODE" != "demo" ]; then
  echo "This runtime only permits TRADING_MODE=demo" >&2
  exit 1
fi
export TRADING_MODE

if { [ -n "${BYBIT_DEMO_API_KEY:-}" ] && [ -z "${BYBIT_DEMO_API_SECRET:-}" ]; } ||
   { [ -z "${BYBIT_DEMO_API_KEY:-}" ] && [ -n "${BYBIT_DEMO_API_SECRET:-}" ]; }; then
  echo "Configure both Bybit Demo credentials or leave both empty" >&2
  exit 1
fi

echo "Applying database migrations..."
python -m alembic upgrade head
echo "Database migrations completed."
