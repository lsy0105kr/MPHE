#!/usr/bin/env bash
# Interactive local MPHE demo launcher (run inside WSL/Linux).
set -Eeuo pipefail

DEMO_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
parties="" threshold="" port="" query_mode="cipher" packing="horizontal"
data_dir="$DEMO_ROOT/local/enrollments"
interactive=1 build=1 check_only=0
python_bin="${MPHE_PYTHON:-$DEMO_ROOT/.venv/bin/python}"

usage() {
    cat <<'HELP'
Usage: ./demo.sh [options]
  --parties N         Company count, N >= 2 (default: 3)
  --threshold X       Matching threshold in [-1, 1] (default: 0.5)
  --query-mode M      Query path: cipher (encrypted query) or plain (default: cipher)
  --packing P         Database layout: none, horizontal or vertical (default: horizontal)
  --port P            Local HTTP port (default: 8765)
  --data-dir PATH     Persistent employee registry directory
  --non-interactive   Use defaults for omitted values; do not prompt
  --interactive       Prompt for omitted values (default)
  --no-build          Reuse the existing C++ binary
  --check             Validate configuration/prerequisites; do not build or start
  -h, --help          Show help

No packages or models are downloaded. Ctrl+C stops server and C++ worker.
HELP
}
fail() { printf 'Error: %s\n' "$*" >&2; exit 1; }
while (($#)); do
    case "$1" in
        --parties|--threshold|--port|--data-dir|--query-mode|--packing)
            (($# >= 2)) || fail "Missing value for $1"
            case "$1" in
                --parties) parties="$2";; --threshold) threshold="$2";;
                --packing) [[ "$2" == none || "$2" == horizontal || "$2" == vertical ]] || fail "--packing must be none, horizontal or vertical"; packing="$2";;
                --query-mode) [[ "$2" == plain || "$2" == cipher ]] || fail "--query-mode must be plain or cipher"; query_mode="$2";;
                --port) port="$2";; --data-dir) [[ -n "$2" ]] || fail "--data-dir cannot be empty"; data_dir="$2";;
            esac
            shift 2;;
        --non-interactive) interactive=0; shift;;
        --interactive) interactive=1; shift;;
        --no-build) build=0; shift;;
        --check) check_only=1; shift;;
        -h|--help) usage; exit 0;;
        *) fail "Unknown option: $1 (see --help)";;
    esac
done
cd -- "$DEMO_ROOT"
printf '\n== MPHE DEMO ==\n12/14 Research demo\n'
[[ -x "$python_bin" ]] || fail "Python environment missing: $python_bin. Prepare .venv using docs/arcface-benchmark.md."

ask() {
    local label="$1" fallback="$2" answer=""
    if ((interactive)); then
        printf '%s [%s]: ' "$label" "$fallback" >&2
        if ! IFS= read -r answer; then printf '\n' >&2; fi
    fi
    printf '%s' "${answer:-$fallback}"
}
[[ -n "$parties" ]] || parties="$(ask 'Companies (N >= 2)' 3)"
[[ -n "$threshold" ]] || threshold="$(ask 'Threshold (-1 .. 1)' 0.5)"
[[ -n "$port" ]] || port="$(ask 'HTTP port' 8765)"

"$python_bin" - "$parties" "$threshold" "$port" <<'PY'
import math, sys
try:
    n, threshold, port = int(sys.argv[1]), float(sys.argv[2]), int(sys.argv[3])
    if not sys.argv[1].isascii() or not sys.argv[1].isdigit() or n < 2:
        raise ValueError('company count must be an integer >= 2')
    if not math.isfinite(threshold) or not -1 <= threshold <= 1:
        raise ValueError('threshold must be finite and within [-1, 1]')
    if not 1 <= port <= 65535:
        raise ValueError('port must be an integer in [1, 65535]')
except (ValueError, OverflowError) as exc:
    sys.exit('Invalid configuration: '+str(exc))
PY
export NO_ALBUMENTATIONS_UPDATE=1
export MPLCONFIGDIR="${MPLCONFIGDIR:-${TMPDIR:-/tmp}/mphe-matplotlib}"
"$python_bin" - <<'PY'
import importlib.util, sys
missing = [p for p in ('numpy', 'cv2', 'insightface', 'onnxruntime', 'onnx')
           if importlib.util.find_spec(p) is None]
if missing:
    sys.exit('Missing Python dependencies: '+', '.join(missing)+'. See requirements-arcface.txt.')
PY
for model_file in det_500m.onnx w600k_mbf.onnx; do
    [[ -f "$DEMO_ROOT/local/models/buffalo_sc/$model_file" ]] || fail "Missing local buffalo_sc/$model_file. See docs/arcface-benchmark.md."
done
if ((build)); then
    command -v cmake >/dev/null || fail 'cmake is required (or use --no-build with an existing binary).'
else
    [[ -x "$DEMO_ROOT/build/mpckks_membership" ]] || fail 'C++ binary missing. Run without --no-build.'
fi
printf '\nCompanies: %s  |  threshold: %s  |  port: %s\nRegistry: %s\n' "$parties" "$threshold" "$port" "$data_dir"
if ((check_only)); then
    printf 'Check OK. No server started; port availability is checked on launch.\n'
    exit 0
fi
next_port=8766
while ! "$python_bin" - "$port" <<'PY'
import socket, sys
try:
    port=int(sys.argv[1])
    if not 1 <= port <= 65535: raise ValueError('port must be in [1,65535]')
except ValueError as exc:
    sys.exit(str(exc))
with socket.socket() as listener:
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        listener.bind(('127.0.0.1', port))
    except (OSError, ValueError) as exc:
        sys.exit(f'Port {sys.argv[1]} unavailable: {exc}. Stop the previous demo or choose another port.')
PY
do
    if ((!interactive)); then exit 1; fi
    port="$(ask 'Another HTTP port' "$next_port")"
    next_port=$((next_port+1))
done
if ((build)); then
    printf '\nBuilding C++ worker…\n'
    if [[ ! -f "$DEMO_ROOT/build/CMakeCache.txt" ]]; then
        configure=(cmake -S "$DEMO_ROOT" -B "$DEMO_ROOT/build" -DCMAKE_BUILD_TYPE=Release)
        if [[ -d "$DEMO_ROOT/build/openfhe-install" ]]; then
            configure+=("-DCMAKE_PREFIX_PATH=$DEMO_ROOT/build/openfhe-install")
        fi
        "${configure[@]}"
    fi
    cmake --build "$DEMO_ROOT/build" --parallel 2
fi
printf '\nOpen http://localhost:%s\nPress Ctrl+C to stop.\n\n' "$port"
exec "$python_bin" "$DEMO_ROOT/scripts/webcam_demo.py" \
    --parties "$parties" --threshold "$threshold" --port "$port" --data-dir "$data_dir" \
    --query-mode "$query_mode" --packing "$packing"
