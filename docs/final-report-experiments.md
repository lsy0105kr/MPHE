# Final report experiment guide

This guide follows §§4.1–4.5 of *Multi-Party Fuzzy Membership Testing with Leveled CKKS*. Run commands from the repository root of the indicated checkout. The [build instructions](../README.md#environment-and-build) apply to the main worker. Face-data runs also need the [Python environment and model](../demo/README.md#setup) and local dataset inputs.

A **code snapshot** identifies the source that can be inspected or checked out. A **result commit** identifies a Git revision containing the recorded measurements. **Needs verification (확인 필요)** marks an execution commit, command, or artifact that the records do not establish. Use a separate scratch checkout of the pinned revision for scripts that rewrite tracked result files.

| Report section | Measurement | Execution code / source snapshot | Recorded results |
| --- | --- | --- | --- |
| [§4.1](#41-dynamic-membership-and-ciphertext-reuse) | Dynamic membership and reuse | [`6542a2a`][dynamic-code] is named in the run record | [`6ab6b21`][dynamic-results] adds the result summary |
| [§4.2](#42-packing-and-query-latency) | Fixed-roster packing and query latency | Execution commit needs verification. The first matching snapshot is [`edbcb83`][packing-first] | December 11 measurements retained at [`bd12110`][packing-results] and carried into [`6ab6b21`][benchmark-record] |
| [§4.3](#43-threshold-rules-and-error-rates) | Threshold rules and 192-person gate (Table 3) | Original score-generation commit needs verification. The report snapshot contains the [testbench driver][benchmark-driver] | [`6ab6b21`][benchmark-record] contains the report rows |
| [§4.3](#43-threshold-rules-and-error-rates) | Plaintext gallery-size comparison (Table 4) | Exact execution commit and standalone normal-photo command need verification | Aggregate counts recorded at [`8ce031f`][experiments-first] and retained at [`6ab6b21`][report-snapshot]; see [the counts below](#gallery-size-comparison-table-4) |
| [§4.4](#44-continuous-frames) | YouTube Faces recognition metrics | Drivers present at [`8ce031f`][experiments-first]; exact execution commit needs verification | Results introduced at [`8ce031f`][experiments-first]; pose table header fixed at [`79a32e8`][pose-format]; [`6ab6b21`][report-snapshot] contains the report snapshots |
| [§4.4](#44-continuous-frames) | Single-key packing with 1 and 16 frames (Table 6) | [`testbench/pack16/run.py`](../testbench/pack16/run.py), stored at [`befe324`][pack16-code] | [`testbench/pack16/RESULTS.md`](../testbench/pack16/RESULTS.md) records the 25 December run; the report's Table 6 holds these values |
| [§4.4](#44-continuous-frames) | Embedding extraction timing | [`7b64002`][embedding-code] contains the timing script; exact execution commit needs verification | [`7b64002`][embedding-results] contains the original record; `09a9219` imports the same reported timing values |
| [§4.5](#45-approximate-aggregate-circuit) | Separate single-key threshold circuit | [`09a9219`][circuit-code] contains the benchmark and its driver; the run was made on 24 December from the same sources | [`09a9219`][circuit-results] contains the report's measurements |

## 4.1 Dynamic membership and ciphertext reuse

[Runner at the execution commit][dynamic-code] · [worker source](../src/worker.h) · [report result][dynamic-results]

Use the worker built from `6542a2a` for a historical rerun. The runner constructs synthetic normalized embeddings for 16 and 17 people per company, runs both fixed and dynamic configurations, and measures the join, enrollment, leave, and query stages.

```bash
./testbench/run_dynamic_membership.sh --repeats 5 --followups 5
```

Each run writes its output in `local/dynamic-membership-bench/<UTC>/`, including `run.json`, `measurements.jsonl`, `verification.jsonl`, and `RESULTS.md`. The tracked Markdown result at `6ab6b21` records the measured times and reuse checks. For a shorter synthetic run, use `--repeats 1 --followups 1`.

## 4.2 Packing and query latency

[Testbench launcher](../testbench/run.sh) · [evaluation driver][benchmark-driver] · [historical tables][packing-results] · [historical JSON][benchmark-json]

Place the LFW images under `local/lfw/lfw/` and prepare the optional face model. The testbench runs each fixed-roster packing with both plaintext and encrypted queries and reports CKKS core query latency separately from enrollment changes. It also computes the threshold table unless `--table2-only` is selected.

```bash
./testbench/run.sh --dataset lfw --dataset-dir local/lfw/lfw \
  --sizes 1,8,16,17,32,64 --packings none,horizontal,vertical,diagonal \
  --parties 3 --queries 20 --model buffalo_sc --threshold 0.5 --no-write
```

`--no-write` preserves the tracked Markdown and JSON files. The run can generate ignored caches under `local/`. The report's six-size series is Table 1 in the historical Markdown and `table1` in the JSON. The 48 latency cells first appear at `edbcb83`; both full result files have identical contents at `bd12110` and `6ab6b21`.

## 4.3 Threshold rules and error rates

### Threshold rules (Table 3)

[Historical evaluator][benchmark-driver] · [Table 2 in the benchmark record][benchmark-record] · [machine-readable results][benchmark-json]

Use the same LFW input as §4.2. The driver splits identities, chooses thresholds on development scores, then evaluates test scores and the separate 192-person gate. The submitted report selects six rules from the historical benchmark table. The current benchmark includes later comparison columns as well.

```bash
./testbench/run.sh --dataset lfw --dataset-dir local/lfw/lfw \
  --model buffalo_sc --table2-only --threshold 0.5 --no-write
```

The driver reuses `local/testbench-lfw-buffalo_sc-ckks.npy` when present. Add `--fresh` to regenerate the CKKS scores. It also uses or regenerates the local embeddings cache.

### Gallery-size comparison (Table 4)

The report's all-photo comparison uses plaintext scores and galleries of 100, 192, and 500. The eligible unenrolled photo pool varies with the gallery. The recorded aggregate counts match the report:

| Threshold | 100 enrolled | 192 enrolled | 500 enrolled |
| --- | ---: | ---: | ---: |
| 0.231 | 1106 / 10396 | 1743 / 10039 | 3110 / 8326 |
| 0.293 | 79 / 10396 | 143 / 10039 | 358 / 8326 |
| 0.359 | 3 / 10396 | 7 / 10039 | 27 / 8326 |

The [report result snapshot][report-snapshot] contains the archived measurement; the submitted PDF's Table 4 gives the corresponding percentages. The `--table2-only` command above evaluates a different query protocol. A standalone command for this gallery-size comparison needs verification.

## 4.4 Continuous frames

### YouTube Faces recognition

[Data preparation](../experiments/ytf_prep.py) · [decision rules][ytf-rules-code] · [decision-rule results][ytf-rules-results] · [burst results][ytf-burst-results] · [same/different recording results][ytf-pose-results]

Use a scratch checkout at `6ab6b21`. The evaluation reads `local/ytf/selection.json`, `local/ytf/emb-buffalo_sc.npz`, and `local/lfw-all-buffalo_sc.npz`. To prepare them from the datasets, provide LFW as in §4.2 and place the YTF aligned image archive, extracted `headpose_DB/`, and `YTFErrors.csv` under `local/ytf/`. Then run:

```bash
.venv/bin/python experiments/ytf_prep.py select --people 400
.venv/bin/python experiments/ytf_prep.py extract --archive local/ytf/aligned_images_DB.tar.gz
.venv/bin/python experiments/ytf_prep.py embed --det 640 --border 0 --shard 0/1
.venv/bin/python experiments/ytf_prep.py merge --det 640 --border 0 --shard 0/1
.venv/bin/python -c 'from experiments.common import cache_embeddings, lfw_all_paths; cache_embeddings("local/lfw-all-buffalo_sc.npz", *lfw_all_paths())'
```

Run the recognition drivers after preparing the caches.

```bash
.venv/bin/python experiments/exp7_ytf_rules/run.py
.venv/bin/python experiments/exp6_ytf_burst/run.py
.venv/bin/python experiments/exp5_ytf_pose/run.py
```

Run the rules driver before the burst driver, which reads the rule selected on development data. Each driver writes `RESULTS.md` and `results.json` within its experiment directory. The report's Table 5 uses plaintext scores, calibrates rules on development identities, and reports FNMR on test identities.

### Single-key 1- and 16-frame packing (Table 6)

Table 6 is the record for the separate single-key test on 192 registrations. The fixed-roster runner from §4.2 measures a different pipeline.

[`testbench/pack16/run.py`](../testbench/pack16/run.py) is the measurement program and [`testbench/pack16/RESULTS.md`](../testbench/pack16/RESULTS.md) records the run of 25 December 2026 on the OpenFHE Python package 1.6.1.0 with two threads. The report's Table 6 holds the values of this run.

```bash
.venv/bin/pip install openfhe==1.6.1.0.22.4
OMP_NUM_THREADS=2 .venv/bin/python testbench/pack16/run.py 5
```

### Embedding extraction timing

[Timing script][embedding-code] · [original timing results][embedding-results]

After preparing the LFW and YouTube Faces frame directories and face model, run in a scratch checkout:

```bash
.venv/bin/python testbench/embedding_time.py --images 100
```

The script writes `testbench/RESULTS_embedding_time.md`. The YTF results used for the report are 42.4 ms median and 68.9 ms maximum per frame. The reported end-to-end time combines frame acquisition with the fixed-roster encrypted-query time in §4.2.

## 4.5 Approximate aggregate circuit

[C++ benchmark][circuit-code] · [Python driver][circuit-runner] · [recorded results][circuit-results]

The report's setting is 192 enrolled people at θ = 0.293 with a 50-bit scale. The driver first picks the number of comparison-polynomial applications: the smallest one whose gate decisions equal those of score disclosure on every gate query, which is five for 192 people. That circuit consumes 29 levels (1 for the inner product, 20 for the comparison, 8 for the OR) and runs at ring dimension 131072. Over 20 real gate queries the median query time is 14.458 s (12.883 to 16.555 s) with 3,399 MB peak memory, and all 20 decisions equal those of score disclosure. The score-disclosure circuit measured by the same program takes 0.009 s.

Build the worker, prepare the LFW embeddings and CKKS score caches from §4.3, then build and run the benchmark:

```bash
DEPS_PREFIX="/path/to/openfhe-install"
cmake -S experiments/exp1_compare_depth -B experiments/exp1_compare_depth/build \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$DEPS_PREFIX"
cmake --build experiments/exp1_compare_depth/build --parallel 2
.venv/bin/python experiments/exp1_compare_depth/run.py
```

`./testbench/run_all.sh exp1` does the same. The driver also measures 384 and 768 people and rewrites `RESULTS.md` and `results.json` in the experiment directory, so use a scratch checkout to keep the record. One circuit can be timed alone on a CSV of score rows (192 values per row):

```bash
OMP_NUM_THREADS=2 /usr/bin/time -v \
  experiments/exp1_compare_depth/build/compare_depth \
  --n 192 --k 5 --delta 50 --theta 0.293 --scores scores.csv
```

The timing uses a single key, a simulated inner product and a separate approximate-aggregate circuit, so it is not the query time of the three-company pipeline. An earlier run of this experiment (six applications, depth 33, 30,098 ms, 3,806 MB on one synthetic vector) is kept at [`6ab6b21`][circuit-results-earlier] and is not the one reported.

[dynamic-code]: https://github.com/lsy0105kr/MPHE/blob/6542a2aeccf6da31184541a7190dfbfa5d2ad2cb/testbench/run_dynamic_membership.sh
[dynamic-results]: https://github.com/lsy0105kr/MPHE/blob/6ab6b218e406623070b2f209c5ae6b80b52d312d/testbench/RESULTS_dynamic_membership.md
[packing-first]: https://github.com/lsy0105kr/MPHE/commit/edbcb835e104ed558fdd7eb3411557cc3940eaf8
[packing-results]: https://github.com/lsy0105kr/MPHE/blob/bd12110a17d4938cd35ac07f8683eeea0b59eb3b/testbench/RESULTS.md
[benchmark-json]: https://github.com/lsy0105kr/MPHE/blob/6ab6b218e406623070b2f209c5ae6b80b52d312d/testbench/latest.json
[benchmark-record]: https://github.com/lsy0105kr/MPHE/blob/6ab6b218e406623070b2f209c5ae6b80b52d312d/testbench/RESULTS.md
[benchmark-driver]: https://github.com/lsy0105kr/MPHE/blob/6ab6b218e406623070b2f209c5ae6b80b52d312d/testbench/evaluate.py
[experiments-first]: https://github.com/lsy0105kr/MPHE/commit/8ce031f12e52cf4d6af20c2700c3bd8f311145d7
[report-snapshot]: https://github.com/lsy0105kr/MPHE/tree/6ab6b218e406623070b2f209c5ae6b80b52d312d
[pose-format]: https://github.com/lsy0105kr/MPHE/commit/79a32e84ea28b75999a97c31005927ee28fead1e
[ytf-rules-code]: https://github.com/lsy0105kr/MPHE/blob/6ab6b218e406623070b2f209c5ae6b80b52d312d/experiments/exp7_ytf_rules/run.py
[ytf-rules-results]: https://github.com/lsy0105kr/MPHE/blob/6ab6b218e406623070b2f209c5ae6b80b52d312d/experiments/exp7_ytf_rules/RESULTS.md
[ytf-burst-results]: https://github.com/lsy0105kr/MPHE/blob/6ab6b218e406623070b2f209c5ae6b80b52d312d/experiments/exp6_ytf_burst/RESULTS.md
[ytf-pose-results]: https://github.com/lsy0105kr/MPHE/blob/6ab6b218e406623070b2f209c5ae6b80b52d312d/experiments/exp5_ytf_pose/RESULTS.md
[embedding-code]: https://github.com/lsy0105kr/MPHE/blob/7b64002ec8047c34e87ae5dd08cbaf819da13a46/testbench/embedding_time.py
[embedding-results]: https://github.com/lsy0105kr/MPHE/blob/7b64002ec8047c34e87ae5dd08cbaf819da13a46/testbench/RESULTS_embedding_time.md
[circuit-code]: https://github.com/lsy0105kr/MPHE/blob/09a92192ae3d6be3c5f61a7aa7d0715a8da002c8/experiments/exp1_compare_depth/compare_depth.cpp
[circuit-runner]: https://github.com/lsy0105kr/MPHE/blob/09a92192ae3d6be3c5f61a7aa7d0715a8da002c8/experiments/exp1_compare_depth/run.py
[circuit-results]: https://github.com/lsy0105kr/MPHE/blob/09a92192ae3d6be3c5f61a7aa7d0715a8da002c8/experiments/exp1_compare_depth/RESULTS.md
[circuit-results-earlier]: https://github.com/lsy0105kr/MPHE/blob/6ab6b218e406623070b2f209c5ae6b80b52d312d/experiments/exp1_compare_depth/RESULTS.md
[pack16-code]: https://github.com/lsy0105kr/MPHE/blob/befe3242fd0dd53d0990d34f2ecf52747c7fdac1/testbench/pack16/run.py
