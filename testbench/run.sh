#!/usr/bin/env bash
# Usage: ./testbench/run.sh [--dataset NAME --dataset-dir DIR] [--sizes 10,100,1000] [--threshold 0.5] ...
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${MPHE_PYTHON:-$ROOT/.venv/bin/python}"
cmake --build "$ROOT/build" --parallel 2 >/dev/null
MPLCONFIGDIR="${MPLCONFIGDIR:-/tmp/mphe-matplotlib}" NO_ALBUMENTATIONS_UPDATE=1 exec "$PY" "$ROOT/testbench/evaluate.py" "$@"
