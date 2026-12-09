#!/usr/bin/env bash
# Usage: ./bench/run.sh [--sizes 1,10,100] [--parties 3] [--repeats 5]
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${MPHE_PYTHON:-$ROOT/.venv/bin/python}"
[[ -x "$PY" ]] || PY=python3
cmake --build "$ROOT/build" --parallel 2 >/dev/null
exec "$PY" "$ROOT/bench/query_latency.py" "$@"
