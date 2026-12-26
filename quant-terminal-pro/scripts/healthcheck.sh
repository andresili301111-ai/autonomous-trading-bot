#!/usr/bin/env bash
set -euo pipefail

PORT="${QTP_PORT:-8050}"

curl -s -o /dev/null -w "MANAGER HTTP %{http_code}\n" "http://127.0.0.1:${PORT}/manager"
curl -s -o /dev/null -w "API HTTP %{http_code}\n" "http://127.0.0.1:${PORT}/api/v1/status"

