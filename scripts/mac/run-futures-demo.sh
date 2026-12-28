#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

if [[ "$(uname -s)" != "Darwin" ]]; then
  echo "ERROR: this runner is intended for macOS." >&2
  exit 1
fi

if [[ ! -f .env ]]; then
  cp .env.example .env
  chmod 600 .env
  echo "Created .env. Add the direct Neon MIGRATION_DATABASE_URL and Bybit Demo Futures credentials, verify the dedicated account, then run again."
  exit 1
fi
chmod 600 .env

if ! grep -Eq '^BYBIT_FUTURES_DEMO_ACCOUNT_CONFIRMED=(true|1|yes)$' .env; then
  echo "ERROR: verify a dedicated Bybit Demo Futures account with no manual open positions/orders." >&2
  echo "Freqtrade sets the account to One-way Mode. After confirming this is safe, set" >&2
  echo "BYBIT_FUTURES_DEMO_ACCOUNT_CONFIRMED=true in .env." >&2
  exit 1
fi

if ! command -v docker >/dev/null 2>&1; then
  echo "ERROR: Docker Desktop is required for the pinned Freqtrade runtime." >&2
  echo "Install and start Docker Desktop, then rerun this command." >&2
  exit 1
fi

if ! docker compose version >/dev/null 2>&1; then
  echo "ERROR: Docker Compose v2 is required." >&2
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  echo "ERROR: Docker Desktop is installed but its engine is not running." >&2
  exit 1
fi

mkdir -p freqtrade/user_data
chmod 700 freqtrade/user_data

COMPOSE=(docker compose --env-file .env -f freqtrade/docker-compose.yml)
"${COMPOSE[@]}" config --quiet

echo "Starting autonomous-trading-bot on Bybit Futures Demo."
echo "Only USDT linear perpetual futures are enabled; leverage is fixed at 1x."
echo "The process is managed by Docker. Stop it with:"
echo "docker compose --env-file .env -f freqtrade/docker-compose.yml down"
"${COMPOSE[@]}" up -d
exec "${COMPOSE[@]}" logs --follow --tail=100 freqtrade
