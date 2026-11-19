#!/usr/bin/env bash
# Lance la copie de test du SI SIAO sur http://localhost:8000
set -e
cd "$(dirname "$0")"
if [ ! -d .venv ]; then
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi
[ "$1" = "--reset" ] && .venv/bin/python -m app.seed --reset || .venv/bin/python -m app.seed
exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port "${PORT:-8000}" --reload
