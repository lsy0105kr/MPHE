# MPHE

OpenFHE 1.6.1 N-of-N CKKS matching over normalized 512-dimensional vectors. The C++ worker keeps encrypted database blocks in memory, computes similarity scores, and combines partial decryptions from every active company. Dynamic company membership supports A·B → A·B·C → A·C without restarting the worker or re-encrypting surviving companies' database blocks.

## Build

Requirements: a C++17 compiler, CMake 3.16+, OpenFHE **1.6.1**, and nlohmann_json 3.2.0+. Set `CMAKE_PREFIX_PATH` to the installed dependencies:

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release \
  -DCMAKE_PREFIX_PATH=/path/to/openfhe-install
cmake --build build --parallel 2
```

For an existing WSL installation, the prefix can be `$HOME/MPHE/build/openfhe-install`. Python 3.10+ is needed only for the client and regression tests; the C++ worker does not require Python, a face model, or a browser.

## Run

Start the interactive shell; it initializes one persistent worker automatically:

```bash
./mphe.sh                 # A·B, horizontal, plaintext query, threshold 0.7
./mphe.sh --parties 3     # A·B·C
./mphe.sh --example       # automatically run A·B → A·B·C → A·C
```

Inside the shell:

```text
add A alice --sample 0
add B bob --sample 1
query bob
join C
add C carol --sample 2
query carol
leave B
query bob
query carol
status
fingerprints
quit
```

`query bob` returns PASS before B leaves and DENY afterwards; `query carol` still returns PASS. Results show scores, active companies, the joint-key epoch, database encryption counts, and the worker ID/PID in readable text. `help` lists all commands. `--sample 0` through `--sample 511` generate distinct synthetic unit vectors for checking the pipeline.

For actual embeddings, use `add A alice ./alice.txt` and `query ./query.txt`. A vector file contains 512 whitespace-separated numbers, a JSON array, or an object with a `values` array. Values must be finite and L2-normalized (tolerance `1e-5`). `query ID` reuses the input vector saved during this session, including after its enrollment or company is removed. `remove ID` deletes an enrollment; `threshold 0.8` changes the threshold.

Commands can also be piped into the shell or supplied with `./mphe.sh < commands.txt`. A malformed command stops a batch with a nonzero exit code; interactive input errors leave the session running. All keys and database blocks live in memory and disappear when the shell exits. Worker stderr logs are saved under `local/cli/`. The shell uses Python's standard library internally; override the interpreter with `MPHE_PYTHON` if needed.

### Direct worker protocol

The low-level executable remains available for programmatic clients:

```bash
./build/mpckks_membership --worker --parties 2 --packing horizontal --dynamic-companies
```

It reads one JSON request per line from stdin and writes one JSON response per line to stdout. Startup returns its status. Requests carry an `op` and optional `request_id`; responses echo the ID and include `ok` and `worker`. Diagnostics go to stderr. `scripts/cpp_worker.py` provides the Python client.

| Operation | Fields / behavior |
| --- | --- |
| `init` | `threshold`, `enrollments`; once per worker |
| `add` / `add_many` | `enrollment` / `enrollments`; enroll under an active company |
| `remove` / `remove_many` | `id` / `ids`; remove enrolled vectors |
| `query` | `query: {id, values}`, optional `query_mode`, `trace`, `precision_debug` |
| `set_threshold` | `threshold` in [-1, 1] |
| `status` | Reserialize stored ciphertexts and return `verified_fingerprints` |
| `join` / `leave` | `company`; dynamic mode only, at least two active companies |

Gallery changes trigger a lazy packing rebuild at the next query. An unchanged horizontal block retains its ciphertext. `template_encrypt_count` counts database ciphertext encryptions, and `worker_id` identifies the persistent process.

## Packing layouts

Static mode omits `--dynamic-companies` and supports `query_mode="plain"` or `"cipher"` (default). Dynamic mode requires horizontal packing and a plaintext query (default).

| Layout | Database | Query circuit | Result ciphertexts |
| --- | --- | --- | --- |
| none | one vector per ciphertext, 512 slots | multiplication and 9 rotations per vector | one per vector |
| horizontal | up to 16 vectors per ciphertext, per company | multiplication, 9 rotations, slot mask per block | sum of company block counts |
| vertical | 512 coordinate ciphertexts | 512 scalar multiplications for a plaintext query | 1 |
| diagonal | 512 diagonal ciphertexts | 511 query rotations, 512 multiplications | 1 |

Horizontal slot masks retain scores at slots 0, 512, 1024, … before score conversion and decryption. Vertical and diagonal layouts rebuild all coordinate or diagonal ciphertexts after gallery changes.

## Dynamic company membership

The C++ worker's `--dynamic-companies` option uses horizontal packing and a plaintext query. Each company has its own database key and rotation keys. The worker switches the masked score ciphertexts to the active roster's joint key and fuses one partial decryption per active company.

```bash
./build/mpckks_membership --worker --parties 2 --packing horizontal --dynamic-companies
```

After `init`, send `{"op":"join","company":"C"}` and use `add` or `add_many` to enroll C's employees. Send `{"op":"leave","company":"B"}` to remove B and its employees. Each change starts a new joint-key epoch and creates fresh score conversion keys for the active roster. Run a query to finish any pending gallery rebuild. The `status` request then recomputes each stored horizontal block's fingerprint. `precision_debug` in this mode reports the final fused scores.

The integration tests exercise A·B → A·B·C → A·C in one worker. They reserialize the stored blocks to verify that A·B fingerprints survive the join and A·C fingerprints survive the departure. They also check that the worker ID and PID stay unchanged, database encryption counts grow only for C's new blocks, B no longer matches after leaving, and C still matches. Coverage includes a query immediately after joining with no C enrollments, multiple blocks per company, and replacing an enrollment under the same ID.

```bash
python3 -m unittest discover -s tests -p 'test_company_membership.py' -v
PYTHONPATH=tests python3 -m unittest -v \
  test_packing.PackingTests.test_horizontal_packs_sixteen_people \
  test_packing.PackingTests.test_horizontal_reencrypts_only_changed_block
```

## Cryptographic path

In static mode, A alone calls `KeyGen()`. Every other party calls `MultipartyKeyGen(pk_A, false, true)` with the same `pk_A`. Public-key, key-switch, EvalMult, EvalSum (layout none) and rotation-key (horizontal, diagonal) contributions are combined by balanced binary trees. No joint secret key is constructed.

Scores are decrypted with A's `MultipartyDecryptLead`, the other parties' `MultipartyDecryptMain`, and `MultipartyDecryptFusion` with N shares per result ciphertext. All N parties are required. No bootstrapping is used.

| Setting | Value |
| --- | --- |
| Library | OpenFHE 1.6.1 |
| Embedding | 512D unit vectors |
| Multiplicative depth / scaling | 3 / 50 bits |
| Security / ring dimension | `HEStd_128_classic` / 16384 |
| Slots | 512 (none), 8192 (horizontal, vertical, diagonal) |
| Default threshold / numerical tolerance | 0.5 / `1e-4` |

## Validation

The worker protocol and membership tests use Python's standard library and the real OpenFHE binary:

```bash
python3 -m unittest discover -s tests -p 'test_company_membership.py' -v
python3 -m unittest discover -s tests -p 'test_worker.py' -v
python3 -m unittest discover -s tests -p 'test_worker_cli.py' -v
python3 -m unittest discover -s tests -p 'test_inputs.py' -v
python3 -m unittest discover -s tests -p 'test_packing.py' -v
```

## Benchmarks and results

- [Benchmark summary](testbench/SUMMARY.md) covers packing layouts, query latency, and threshold rules.
- [Full benchmark tables](testbench/RESULTS.md) and [machine-readable measurements](testbench/latest.json) contain the recorded results.
- [Dynamic company membership benchmark](testbench/RESULTS_dynamic_membership.md) covers joins, leaves, ciphertext reuse, and query costs.
- [One-bit encrypted membership output](experiments/exp1_compare_depth/RESULTS.md) and [embedding extraction](testbench/RESULTS_embedding_time.md) report costs for those stages.
- [Testbench instructions](testbench/README.md) cover setup and reproduction.

Face extraction requires the optional dependencies in `requirements-arcface-lock.txt`. Use `scripts/embed_manifest.py` to convert an image manifest into normalized embeddings.

## Scope and documents

This is a single-process research implementation. It holds every secret-key share and the FP64 reference vectors in one worker. Fusion reveals numeric scores, and the threshold comparison runs in plaintext. Decryption requires all active companies; distributed execution and computation integrity proofs are outside the implementation scope.

- [Threshold output and DB validation design notes](docs/threshold-output-and-db-validation.md)
- [Archived web demo, setup, and presentation materials](demo/README.md)

Local inputs, model weights, embeddings, keys, logs, and build outputs remain ignored by Git.
