#!/usr/bin/env bash
set -euo pipefail

DASHBOARD_DIR="${1:-/home/ubuntu/quant/dashboard}"
PORT="${QTP_PORT:-8050}"

cd "$DASHBOARD_DIR"

if ss -ltnp 2>/dev/null | grep -q ":${PORT}"; then
  echo "Port ${PORT} is already in use. Dashboard may already be running."
  ss -ltnp | grep ":${PORT}" || true
  exit 0
fi

nohup ./venv/bin/python app.py > dashboard.log 2>&1 &
echo "Dashboard started on port ${PORT}"
echo "Log: ${DASHBOARD_DIR}/dashboard.log"
echo "Open: http://SERVER_IP:${PORT}/manager"

