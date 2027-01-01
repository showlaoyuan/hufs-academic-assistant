#!/bin/sh
set -eu
cd "$(dirname "$0")"
PYTHON_BIN="${PYTHON:-python3}"
"$PYTHON_BIN" - <<'PY'
import sys
if sys.version_info < (3, 11):
    raise SystemExit("Python 3.11 or newer is required")
PY
if [ ! -x .venv/bin/python ]; then
  "$PYTHON_BIN" -m venv .venv
fi
.venv/bin/python -m pip install --upgrade pip
.venv/bin/python -m pip install -r requirements-demo.txt
.venv/bin/python build_demo_index.py
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m unittest discover -s demo/tests -v
echo "Setup complete. Start Demo Mode with: bash start-demo.sh"
