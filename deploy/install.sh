#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
python3.12 -m venv .venv
.venv/bin/python -c "import sys; assert sys.version_info[:2] == (3,12)"
.venv/bin/python -m pip install -c deploy/constraints.txt -e '.[dev]'
if [ ! -e .env ]; then .venv/bin/python scripts/setup.py; fi
test -s config/mqtt/users.passwd
.venv/bin/python -m pip check
.venv/bin/python -m pytest -q
