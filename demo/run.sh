#!/usr/bin/env bash
# Interactive local MPHE demo launcher (run inside WSL/Linux).
set -Eeuo pipefail

DEMO_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(cd -- "$DEMO_ROOT/.." && pwd)"
port=""
data_dir="$PROJECT_ROOT/local/enrollments"
interactive=1 build=1 check_only=0
python_bin="${MPHE_PYTHON:-$PROJECT_ROOT/.venv/bin/python}"

usage() {
    cat <<'HELP'
Usage: ./demo/run.sh [options]
  --port P            Local HTTP port (default: 8765)
  --data-dir PATH     Persistent employee registry directory
  --non-interactive   Use defaults for omitted values; do not prompt
  --interactive       Prompt for omitted values (default)
  --no-build          Reuse the existing C++ binary
  --check             Validate configuration/prerequisites; do not build or start
  -h, --help          Show help

Company count, threshold, packing layout and query encryption are set in the web UI.
No packages or models are downloaded. Ctrl+C stops server and C++ worker.
HELP
}
fail() { printf 'Error: %s\n' "$*" >&2; exit 1; }
while (($#)); do
    case "$1" in
        --port|--data-dir)
            (($# >= 2)) || fail "Missing value for $1"
            case "$1" in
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
cd -- "$PROJECT_ROOT"
printf '\n== MPHE DEMO ==\n12/14 Research demo\n'
[[ -x "$python_bin" ]] || fail "Python environment missing: $python_bin. Prepare .venv as described in demo/README.md (Setup)."

ask() {
    local label="$1" fallback="$2" answer=""
    if ((interactive)); then
        printf '%s [%s]: ' "$label" "$fallback" >&2
        if ! IFS= read -r answer; then printf '\n' >&2; fi
    fi
    printf '%s' "${answer:-$fallback}"
}
[[ -n "$port" ]] || port="$(ask 'HTTP port' 8765)"

"$python_bin" - "$port" <<'PY'
import sys
try:
    port = int(sys.argv[1])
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
    [[ -f "$PROJECT_ROOT/local/models/buffalo_sc/$model_file" ]] || fail "Missing local buffalo_sc/$model_file. See demo/README.md (Setup)."
done
if ((build)); then
    command -v cmake >/dev/null || fail 'cmake is required (or use --no-build with an existing binary).'
else
    [[ -x "$PROJECT_ROOT/build/mpckks_membership" ]] || fail 'C++ binary missing. Run without --no-build.'
fi
printf '\nPort: %s\nRegistry: %s\n' "$port" "$data_dir"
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
    if [[ ! -f "$PROJECT_ROOT/build/CMakeCache.txt" ]]; then
        configure=(cmake -S "$PROJECT_ROOT" -B "$PROJECT_ROOT/build" -DCMAKE_BUILD_TYPE=Release)
        if [[ -d "$PROJECT_ROOT/build/openfhe-install" ]]; then
            configure+=("-DCMAKE_PREFIX_PATH=$PROJECT_ROOT/build/openfhe-install")
        fi
        "${configure[@]}"
    fi
    cmake --build "$PROJECT_ROOT/build" --parallel 2
fi
printf '\nOpen http://localhost:%s\nPress Ctrl+C to stop.\n\n' "$port"
exec "$python_bin" "$DEMO_ROOT/scripts/webcam_demo.py" \
    --port "$port" --data-dir "$data_dir"
