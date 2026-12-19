#!/bin/sh
set -eu
cd "$(dirname "$0")"
python3 -m venv .venv
.venv/bin/python -m pip install --cache-dir .runtime/pip-cache -r requirements.txt
npm ci --prefix renderer --cache .runtime/npm-cache --no-audit --no-fund
