#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
    "${HUFS_PYTHON:-python3.12}" -m venv .venv
fi
if ! .venv/bin/python -c 'import httpx, numpy, dotenv, sentence_transformers' 2>/dev/null; then
    .venv/bin/python -m pip install -r integration/requirements-macos.lock
fi
export PYTHONDONTWRITEBYTECODE=1
if [ "${1:-}" = "--check" ]; then
    .venv/bin/python -m pip check
    .venv/bin/python -m unittest integration.test_web_evidence
    exec .venv/bin/python -m integration.verify_runtime
fi
exec .venv/bin/python -m integration.serve "$@"
