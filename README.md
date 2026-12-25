# MPHE — Multi-Party Fuzzy Membership Testing with Leveled CKKS

MPHE models a gate shared by several companies. Given a normalized 512-dimensional query embedding, it checks whether any enrolled embedding meets a similarity threshold. The prototype uses OpenFHE's leveled CKKS scheme to compute similarities against the encrypted gallery.

## How it works

1. A client sends enrollment and query vectors to a persistent C++ worker over a JSON Lines interface. The command-line demo uses synthetic or supplied vectors. The webcam demo extracts face embeddings for a fixed roster.
2. The worker packs enrollment vectors using the selected layout, encrypts the packed blocks, and evaluates similarity scores against the encrypted gallery.
3. The worker combines one partial decryption from each active company. It returns numeric scores and allows the query if at least one score meets the threshold.

The worker simulates all companies in one process and holds the key shares and FP64 reference vectors. The final report's approximate aggregate circuit is measured in a separate single-key benchmark.

### Fixed and dynamic rosters

| Company configuration | Packing | Query modes | Entry point |
| --- | --- | --- | --- |
| Fixed roster | `none`, `horizontal`, `vertical`, `diagonal` | `plain` or `cipher` (worker default) | Direct worker or webcam demo |
| Dynamic roster | `horizontal` | `plain` | `./mphe.sh` or direct worker with `--dynamic-companies` |

In dynamic mode, each company has its own database key. A join or departure changes the joint key used to decrypt scores. Unchanged database blocks belonging to companies that stay in the roster keep their ciphertexts. Any changed blocks are prepared at the next query.

## Repository layout

| Path | Contents |
| --- | --- |
| [`src/`](src/) | OpenFHE worker, packing layouts, and company membership logic |
| [`mphe.sh`](mphe.sh) and [`scripts/`](scripts/) | Dynamic roster shell, Python worker client, and embedding input tools |
| [`demo/`](demo/) | Fixed-roster webcam demo and setup instructions |
| [`testbench/`](testbench/) and [`tests/`](tests/) | Benchmark runners, recorded results, and worker regression tests |
| [Final report experiment guide](docs/final-report-experiments.md) | Code, run commands, and result records for §§4.1–4.5 |

## Environment and build

The commands below target Linux or WSL2. The lab setup used Ubuntu 22.04 under WSL2 with GCC 11.4.

| Component | Dependencies |
| --- | --- |
| C++ worker | C++17 compiler, CMake 3.16+, **OpenFHE 1.6.1** for CKKS, and **nlohmann_json 3.2.0+** for the JSON Lines protocol |
| Dynamic shell and worker tests | Python 3.10+ and the built C++ worker. The client uses the Python standard library and the synthetic demo generates its own vectors. |
| Webcam demo and face-data benchmarks | **InsightFace 0.7.3** with the default `buffalo_sc` model, **ONNX Runtime 1.20.1** on CPU, and the other packages in the [Python lock file](requirements-arcface-lock.txt) |

Use Git inside Linux or WSL2 to check out the repository with LF line endings in the shell launchers. Run commands from the repository root. The [dependency setup](demo/README.md#setup) shows how to install both C++ dependencies into a project-local prefix. Set the prefix below to the actual dependency location.

```bash
DEPS_PREFIX="$PWD/build/openfhe-install"
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="$DEPS_PREFIX"
cmake --build build --parallel 2
```

## Run the demos

### Dynamic roster with synthetic vectors

```bash
./mphe.sh --example
```

The demo follows A·B → A·B·C → A·C. It prints four decisions (`PASS`, `PASS`, `DENY`, `PASS`), checks that the worker and surviving database fingerprints stay the same, and reports three database encryptions. Run `./mphe.sh` for the interactive shell and enter `help` for commands. The shell starts with two companies and a threshold of `0.7` by default.

To use a local embedding, run `add A alice ./alice.txt` and `query ./query.txt` in the shell. Accepted formats are 512 whitespace-separated numbers, a JSON array, or a JSON object with a `values` array. Values must be finite and L2-normalized. `query ID` reuses an input vector from the session. `./mphe.sh < commands.txt` runs a batch. Keys and database blocks live in memory, and worker logs are saved under `local/cli/`. With the model environment set up, the [manifest tool](scripts/embed_manifest.py) converts a manifest of images into embeddings.

### Fixed-roster webcam demo

Complete the optional [Python and model setup](demo/README.md#setup), then run:

```bash
./demo/run.sh --non-interactive --check
./demo/run.sh --non-interactive
```

Open [the local webcam UI](http://localhost:8765/) and use the query encryption switch to select plaintext or encrypted queries. The webcam demo starts with a threshold of `0.5`. The [webcam demo guide](demo/docs/demo-guide.md) covers the UI.

### Direct worker

```bash
# Fixed roster
./build/mpckks_membership --worker --parties 3 --packing horizontal

# Dynamic roster
./build/mpckks_membership --worker --parties 2 --packing horizontal --dynamic-companies
```

The worker accepts one JSON request per line and emits one JSON response per line. Set the threshold in the `init` request. Use `query_mode` in a `query` request to choose `plain` or `cipher` where supported. [The Python client](scripts/cpp_worker.py) wraps the protocol, and the [membership tests](tests/test_company_membership.py) show initialization, enrollment, roster changes, and status checks.

### CKKS worker settings

| Setting | Value |
| --- | --- |
| Multiplicative depth and scale modulus | 3 and 50 bits |
| OpenFHE security preset | `HEStd_128_classic` |
| Logical slots | 512 with `none`, 8,192 with packing |
| Ring dimension for packed layouts | 16,384 |
| Horizontal block capacity | Up to 16 enrollment vectors from the same company |

## Validation

```bash
python3 -m unittest discover -s tests -p 'test_worker_cli.py' -v
python3 -m unittest discover -s tests -p 'test_company_membership.py' -v
```

- [Testbench instructions](testbench/README.md) cover dataset setup, options, and timing definitions.
- [Threshold output and database validation notes](docs/threshold-output-and-db-validation.md) describe the design context.

Keep research inputs, model weights, local embeddings, and generated logs under `local/`. Git ignores these files and the build directory.
