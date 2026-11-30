#!/usr/bin/env bash
# One command for judges. Needs Docker, git and Python 3.12+. No model key.
#   ./judge.sh         install, then nop + oracle + lint + structure on every task
#   ./judge.sh --full  also: replay the whole pipeline from recordings and compare
#                      byte for byte, run the cheating agents, cross-test all tasks
set -euo pipefail
cd "$(dirname "$0")"
export HARBOR_TELEMETRY=0
PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  for c in python3.12 python3.13 python3.14 python3; do
    if command -v "$c" >/dev/null && "$c" -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then PY="$c"; break; fi
  done
fi
[ -n "$PY" ] || { echo "Python 3.12 or newer is required"; exit 1; }
[ -x .venv/bin/python ] || "$PY" -m venv .venv
.venv/bin/python -m pip install -q --retries 10 -r requirements.lock
.venv/bin/python -m pip install -q --no-deps --no-build-isolation -e .
TW=.venv/bin/taskwright
$TW doctor
$TW validate
if [ "${1:-}" = "--full" ]; then
  $TW replay
  $TW distinct
  $TW validate --attacks
fi
