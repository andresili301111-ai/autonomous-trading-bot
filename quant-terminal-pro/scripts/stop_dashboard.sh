#!/usr/bin/env bash
set -euo pipefail

DASHBOARD_DIR="${1:-/home/ubuntu/quant/dashboard}"

pkill -f "${DASHBOARD_DIR}/app.py" || true
echo "Dashboard stop signal sent for ${DASHBOARD_DIR}/app.py"

