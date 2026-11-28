#!/usr/bin/env bash
# One-command demo. Prints JSON Lines (one envelope per scenario).
set -euo pipefail
cd "$(dirname "$0")/.."
if [ ! -d .venv ]; then
  python3 -m venv .venv
  . .venv/bin/activate
  pip install -q -e ".[dev]"
else
  . .venv/bin/activate
fi
exec python -m cortensor_guard demo "$@"
