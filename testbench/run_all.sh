#!/usr/bin/env bash
# Runs the testbench tables, the dynamic membership benchmark and the experiments in experiments/ in order,
# then assembles RESULTS.md.
# Usage: ./testbench/run_all.sh            every step
#        ./testbench/run_all.sh exp1 exp3  only these steps (RESULTS.md is assembled either way)
#        ./testbench/run_all.sh results    only assemble RESULTS.md from the result files already there
# Steps: tables dynamic exp1 exp2a pack16 embedding_time exp2b exp3 exp4 ytf_prep exp5 exp7 exp6 results
# The first six are timed: run them on an idle machine. A step whose data is missing is skipped.
set -uo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
T="$ROOT/testbench"
E="$ROOT/experiments"
DYN="$ROOT/local/dynamic-membership-bench"
PY="${MPHE_PYTHON:-$ROOT/.venv/bin/python}"
LOGS="$ROOT/local/logs/run_all"
export MPLCONFIGDIR="${MPLCONFIGDIR:-/tmp/mphe-matplotlib}" NO_ALBUMENTATIONS_UPDATE=1
MARK='<!-- experiments: evaluate.py keeps everything from this line on -->'
ALL="tables dynamic exp1 exp2a pack16 embedding_time exp2b exp3 exp4 ytf_prep exp5 exp7 exp6 results"

LFW="$ROOT/local/lfw/lfw"
EMB="$ROOT/local/testbench-lfw-buffalo_sc.npz"          # written by the tables step
SCORES="$ROOT/local/testbench-lfw-buffalo_sc-ckks.npy"  # written by the tables step
YTF="$ROOT/local/ytf"

tables() { "$T/run.sh"; }
dynamic() { MPHE_PYTHON="$PY" "$T/run_dynamic_membership.sh" --repo "$ROOT" --output-dir "$DYN" --repeats 5 --followups 5; }
exp1() {
    cmake -S "$E/exp1_compare_depth" -B "$E/exp1_compare_depth/build" -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_PREFIX_PATH="$ROOT/build/openfhe-install" >/dev/null &&
    cmake --build "$E/exp1_compare_depth/build" --parallel 2 >/dev/null &&
    "$PY" "$E/exp1_compare_depth/run.py"
}
exp2a() { OMP_NUM_THREADS=2 "$PY" "$E/exp2_attack_queries/run.py" --part 2a; }
pack16() { OMP_NUM_THREADS=2 "$PY" "$T/pack16/run.py"; }
embedding_time() { OMP_NUM_THREADS=2 "$PY" "$T/embedding_time.py"; }
exp2b() {
    OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
        "$PY" "$E/exp2_attack_queries/run.py" --part 2b
}
exp3() { "$PY" "$E/exp3_nearband/run.py"; }
exp4() { "$PY" "$E/exp4_occlusion/run.py"; }
ytf_prep() {
    "$PY" "$E/ytf_prep.py" select &&
    { [ -d "$YTF/aligned_images_DB" ] || "$PY" "$E/ytf_prep.py" extract --archive "$YTF_ARCHIVE"; } &&
    "$PY" "$E/ytf_prep.py" embed && "$PY" "$E/ytf_prep.py" merge
}
exp5() { "$PY" "$E/exp5_ytf_pose/run.py"; }
exp6() { "$PY" "$E/exp6_ytf_burst/run.py"; }
exp7() { "$PY" "$E/exp7_ytf_rules/run.py"; }

results() {   # tables 1 and 2 as evaluate.py wrote them, then every experiment's own RESULTS.md, one heading level down
    {
        if [ -f "$T/RESULTS.md" ]; then
            sed '/<!-- experiments:/,$d' "$T/RESULTS.md" | sed -e :a -e '/^\n*$/{$d;N;ba' -e '}'
        else   # tables 1 and 2 appear once the tables step has run
            printf '# Testbench results\n\nTables 1 and 2 are missing: the `tables` step has not been run here.\n'
        fi
        printf '\n%s\n\n# Final-report experiments\n\n' "$MARK"
        echo "Assembled by \`run_all.sh\` from each folder's \`RESULTS.md\`. The main tables are in [\`SUMMARY.md\`](SUMMARY.md)."
        dyn="$(ls -d "$DYN"/*/RESULTS.md 2>/dev/null | tail -1)"   # the newest run here, else the recorded one
        for f in "${dyn:-$T/RESULTS_dynamic_membership.md}" "$E"/exp*/RESULTS.md "$T/pack16/RESULTS.md" "$T/RESULTS_embedding_time.md"; do
            [ -f "$f" ] || continue
            d="$(basename "$(dirname "$f")")"
            echo
            sed -e 's/^#/##/' -e "s#](figures/#](../experiments/$d/figures/#g" "$f"
        done
    } > "$T/RESULTS.md.tmp" && mv "$T/RESULTS.md.tmp" "$T/RESULTS.md"
}

missing() {   # prints what a step needs and does not find
    case "$1" in
        dynamic)       [ -x "$ROOT/build/mpckks_membership" ] || echo "the main build (build/mpckks_membership)" ;;
        tables)        [ -d "$LFW" ] || [ -f "$EMB" ] || echo "local/lfw/lfw" ;;
        exp1)          [ -f "$SCORES" ] || echo "the scores cached by the tables step" ;;
        exp3)          { [ -f "$SCORES" ] && [ -f "$E/exp2_attack_queries/attack_margins.npy" ]; } ||
                           echo "the scores cached by the tables step and the attack margins saved by exp2b" ;;
        exp2a|exp2b)   [ -f "$EMB" ] || echo "the embeddings cached by the tables step" ;;
        exp4)          { [ -f "$EMB" ] && [ -d "$LFW" ]; } || echo "local/lfw/lfw and the embeddings cached by the tables step" ;;
        pack16)        "$PY" -c 'import openfhe' 2>/dev/null || echo "the OpenFHE Python package: .venv/bin/pip install openfhe==1.6.1.0.22.4" ;;
        embedding_time)     [ -d "$LFW" ] || echo "local/lfw/lfw" ;;
        ytf_prep)          [ -d "$YTF/aligned_images_DB" ] || [ -f "${YTF_ARCHIVE:-}" ] ||
                           echo "local/ytf/aligned_images_DB, or YTF_ARCHIVE=path/to/aligned_images_DB.tar.gz" ;;
        exp5|exp6|exp7) [ -f "$YTF/emb-buffalo_sc.npz" ] || echo "local/ytf/emb-buffalo_sc.npz (the ytf_prep step)" ;;
    esac
}

[ $# -eq 0 ] && set -- $ALL
for s in "$@"; do
    case " $ALL " in *" $s "*) ;; *) echo "unknown step: $s (steps: $ALL)"; exit 2 ;; esac
done
mkdir -p "$LOGS"
summary=()
for s in $ALL; do   # always in this order, whatever the order of the arguments
    case " $* results " in *" $s "*) ;; *) continue ;; esac
    need="$(missing "$s")"
    if [ -n "$need" ]; then
        echo "[$s] skipped: needs $need"; summary+=("$s skipped"); continue
    fi
    if [ "$s" = ytf_prep ] && [ -f "$YTF/emb-buffalo_sc.npz" ]; then
        echo "[$s] skipped: local/ytf/emb-buffalo_sc.npz is already there (delete it to redo)"; summary+=("$s kept"); continue
    fi
    echo "[$s] started $(date '+%H:%M')"
    start=$SECONDS
    if "$s" > "$LOGS/$s.log" 2>&1; then
        summary+=("$s ok $((SECONDS - start)) s")
    else
        echo "[$s] FAILED: see $LOGS/$s.log"; summary+=("$s FAILED")
    fi
done
printf '%s\n' "${summary[@]}"
case "${summary[*]}" in *FAILED*) exit 1 ;; esac
