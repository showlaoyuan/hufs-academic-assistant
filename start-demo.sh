#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  echo "Run bash setup.sh first." >&2
  exit 1
fi
if [ ! -f .cache/demo/evidence.npy ]; then
  .venv/bin/python build_demo_index.py
fi
exec .venv/bin/python -m demo.server "$@"
