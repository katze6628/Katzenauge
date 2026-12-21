#!/usr/bin/env bash
# Installs Katzenauge into this folder. Does not use sudo or change the system.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

PYTHON="${PYTHON:-python3}"
if ! "$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
  echo "Python 3.11 or newer is needed. On Debian 13: sudo apt install python3 python3-venv" >&2
  exit 1
fi
if ! "$PYTHON" -c 'import ensurepip, venv' 2>/dev/null; then
  echo "Python's venv module is missing. Run: sudo apt install python3-venv" >&2
  exit 1
fi

echo "Creating the private Python environment..."
"$PYTHON" -m venv .venv
echo "Installing the exact tested packages..."
.venv/bin/pip install --quiet --disable-pip-version-check --require-hashes -r backend/requirements.lock
.venv/bin/pip install --quiet --disable-pip-version-check --no-deps -e ./backend

echo
.venv/bin/katzenauge doctor || true
echo
echo "Installed. Start it with: ./katzenauge"
