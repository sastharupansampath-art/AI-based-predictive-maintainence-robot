#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
python3.12 -m venv .venv
.venv/bin/python -m pip install -c deploy/constraints.txt -e '.[dev]'
if [ ! -e .env ]; then .venv/bin/python scripts/setup.py; fi
.venv/bin/python -m pytest -q
