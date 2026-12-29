#!/usr/bin/env bash
# Convenience launcher for Linux and macOS development machines.
# On Windows use start_jarvis.bat.
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
  .venv/bin/python -m pip install --upgrade pip
  .venv/bin/python -m pip install -r backend/requirements.txt
fi

if [ ! -f frontend/dist/index.html ]; then
  (cd frontend && npm install && npm run build)
fi

exec .venv/bin/python desktop/jarvis_desktop.py "$@"
