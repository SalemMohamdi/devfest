#!/usr/bin/env bash
# One-time setup on Mac/Linux (or Git Bash). Run from the repo root:  bash scripts/setup.sh
set -euo pipefail
cd "$(dirname "$0")/.."

PY=python3.11; command -v $PY >/dev/null || PY=python3
if [ -d .venv/Scripts ]; then BIN=.venv/Scripts; else BIN=.venv/bin; fi

echo "1/4 Python virtual env (.venv)"
[ -d .venv ] || $PY -m venv .venv
[ -d .venv/Scripts ] && BIN=.venv/Scripts || BIN=.venv/bin
$BIN/python -m pip install --upgrade pip
$BIN/python -m pip install -r requirements.txt

echo "2/4 .env file"
[ -f .env ] || { cp .env.example .env; echo "   created .env from .env.example"; }

echo "3/4 Frontend packages"
if [ -f frontend/package.json ]; then (cd frontend && npm install); else echo "   frontend/package.json not there yet - skipped"; fi

echo "4/4 Check"
$BIN/python scripts/check_env.py
echo "Done. Activate with:  source $BIN/activate"
