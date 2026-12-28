#!/bin/sh
set -eu

ROOT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)"
cd "$ROOT_DIR"

if [ "$(uname -s)" != "Darwin" ]; then
  echo "This setup script is for macOS." >&2
  exit 1
fi

if [ "$(uname -m)" != "x86_64" ]; then
  echo "This profile targets the Intel Mac runtime (x86_64)." >&2
  exit 1
fi

if ! command -v python3.12 >/dev/null 2>&1; then
  echo "Python 3.12 is required. Install a macOS x86_64 build of Python 3.12, then rerun this script." >&2
  exit 1
fi

PYTHON_VERSION="$(python3.12 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
if [ "$PYTHON_VERSION" != "3.12" ]; then
  echo "Expected Python 3.12; found $PYTHON_VERSION." >&2
  exit 1
fi

if [ ! -d .venv ]; then
  python3.12 -m venv .venv
fi

.venv/bin/python -m pip install --upgrade pip
# Install only the runtime extra. Research, native/C++, and ML packages are not installed.
.venv/bin/python -m pip install --no-cache-dir -e ".[server]"

if [ ! -f .env ]; then
  cp .env.example .env
  chmod 600 .env
  echo "Created .env from .env.example. Add your Neon pooled/direct URLs and a private API token."
else
  chmod 600 .env
  echo "Existing .env preserved."
fi

echo "Setup complete. No database migration or trading process was started."
