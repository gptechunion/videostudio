#!/bin/sh
set -eu
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ] || [ ! -d renderer/node_modules/remotion ]; then
  sh install.sh
fi
exec .venv/bin/python web_app.py --open "$@"
