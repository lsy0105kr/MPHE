#!/usr/bin/env bash
# Usage: ./testbench/naive.sh [--people 50] [--threshold 0.5] [--dataset NAME --dataset-dir DIR]
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${MPHE_PYTHON:-$ROOT/.venv/bin/python}"
cmake --build "$ROOT/build" --parallel 2 >/dev/null
MPLCONFIGDIR="${MPLCONFIGDIR:-/tmp/mphe-matplotlib}" NO_ALBUMENTATIONS_UPDATE=1 exec "$PY" "$ROOT/testbench/naive.py" "$@"
