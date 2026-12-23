#!/usr/bin/env bash
set -euo pipefail
MPHE_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec "${MPHE_PYTHON:-python3}" "$MPHE_ROOT/scripts/worker_cli.py" "$@"
