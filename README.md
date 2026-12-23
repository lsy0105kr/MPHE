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

```bash
./build/mpckks_membership --worker --parties 2 --packing horizontal --dynamic-companies
```

The worker reads one JSON request per line from stdin and writes one JSON response per line to stdout. Startup returns its status. Requests carry an `op` and optional `request_id`; responses echo the ID and include `ok` and `worker`. Diagnostics go to stderr.

Use the Python client to send normalized vectors and manage the roster:

```python
from pathlib import Path
from tempfile import TemporaryDirectory
import sys

sys.path.insert(0, 'scripts')
from cpp_worker import CppWorker


def vector(axis):
    values = [0.0] * 512
    values[axis] = 1.0
    return values


def enrollment(company, axis):
    return dict(id=company, company=company, values=vector(axis))


with TemporaryDirectory() as folder:
    worker = CppWorker(Path('build/mpckks_membership'), 2, Path(folder) / 'worker.log',
                       packing='horizontal', dynamic_companies=True)
    try:
        worker.call('init', threshold=0.7,
                    enrollments=[enrollment('A', 0), enrollment('B', 1)])
        worker.call('query', query=dict(id='q-B', values=vector(1)))
        worker.call('join', company='C')
        worker.call('add', enrollment=enrollment('C', 2))
        worker.call('query', query=dict(id='q-C', values=vector(2)))
        worker.call('leave', company='B')
        result = worker.call('query', query=dict(id='q-C-after-leave', values=vector(2)))
        print(result['query']['ckks_allow'])  # True
        print(worker.call('status')['verified_fingerprints'])
    finally:
        worker.close()
```

Run the example from the repository root. Enrollment and query values must contain 512 finite values with unit L2 norm (tolerance `1e-5`).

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
python3 -m unittest discover -s tests -p 'test_inputs.py' -v
python3 -m unittest discover -s tests -p 'test_packing.py' -v
```

[Testbench](testbench/README.md) covers experiments on real embeddings; [results](testbench/RESULTS.md) record the measured configurations. Face extraction additionally requires the optional dependencies in `requirements-arcface-lock.txt`. `scripts/embed_manifest.py` converts an image manifest into normalized embeddings.

## Scope and documents

This is a single-process research implementation. It holds every secret-key share and the FP64 reference vectors in one worker. Fusion reveals numeric scores, and the threshold comparison runs in plaintext. Decryption requires all active companies; distributed execution and computation integrity proofs are outside the implementation scope.

- [Threshold output and DB validation design notes](docs/threshold-output-and-db-validation.md)
- [Archived web demo, setup, and presentation materials](demo/README.md)

Local inputs, model weights, embeddings, keys, logs, and build outputs remain ignored by Git.
