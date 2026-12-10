# MPHE · 12/14 Demo

Webcam face matching over ArcFace 512D embeddings with OpenFHE v1.6.1 N-of-N CKKS. Term project demo for 2026-12-14.

Three companies in a shared office each hold a share of one joint key. Each encrypts its employees' face templates under the joint public key and hands the ciphertexts to the Gate. A face at the gate camera passes if it matches any employee of any company. No party holds the full secret key, and the union of the employee lists is never assembled in plaintext.

![Demo interface](docs/images/demo-overview.png)

*37 enrollments under placeholder labels. Photos and the camera feed are hidden in this capture.*

## Run

Finish [Setup](#setup) first, then in WSL/Linux:

```bash
./demo.sh
```

```text
== MPHE DEMO ==
12/14 Research demo
Companies (N >= 2) [3]:
Threshold (-1 .. 1) [0.5]:
HTTP port [8765]:
```

Open http://localhost:8765 in Windows Chrome or Edge. Ctrl+C stops the server and the C++ worker.

```bash
./demo.sh --non-interactive --parties 8 --threshold 0.5
./demo.sh --packing vertical
./demo.sh --non-interactive --check    # validate prerequisites only
```

The UI text is Korean. Labels below are given as they appear on screen.

## Demo workflow

1. **카메라 시작** starts the camera.
2. Pick a company, type an employee label, press **등록** (enroll).
3. Press **매칭** (match). The Gate passes the frame if the highest CKKS score is at least the threshold.
4. Change the threshold and press **적용**. Keys and stored ciphertexts are reused.
5. Delete an employee in the **등록 관리** tab, or remove the JPG under `local/enrollments/`.

The left panel (**설정**) holds the threshold, dataset controls and log export. The tabs at the bottom are 프로토콜 (protocol), 성능 (speed), 오차·진단 (error and diagnostics), 등록 관리 (enrollments) and 설정 메모 (setup notes). See the [demo guide](docs/demo-guide.md) for details.

## Packing layouts

Chosen at launch with `--packing` (default `horizontal`). The joint keys and the encrypted gallery are specific to a layout.

| Layout | Database | Query circuit | Result ciphertexts |
| --- | --- | --- | --- |
| none | one person per ciphertext, 512 slots | 1 multiplication, 9 rotations | one per person |
| horizontal | 16 people per ciphertext, 8192 slots | per block: 1 multiplication, 9 rotations, slot mask | people / 16 |
| vertical | ciphertext k holds coordinate k of everyone, 512 ciphertexts | 512 scalar multiplications and additions | 1 |

After the block sums in the horizontal layout, slots other than 0, 512, 1024, ... still hold partial sums. A plaintext mask zeroes them before decryption. The vertical layout uses no rotation or key switching, supports the plaintext query path only, and holds up to 8192 people. A gallery change triggers 512 encryptions per non-empty company at the next query.

The demo uses a plaintext query: the Gate multiplies its own camera embedding into the encrypted database (`plain q × Enc(x)`). The encrypted-query path (`Enc(q) × Enc(x)`) remains in the worker and is compared in the [testbench](testbench/README.md); `--query-mode cipher` selects it for a demo run.

## Datasets and log export

The settings panel can enroll LFW identities (a count per company) and the SOR lab member photos (one team per company), and remove them again. Embeddings are cached under `local/` after the first extraction.

**로그 저장 (.md)** writes the session to `local/logs/`: settings, enrollments with plaintext previews and ciphertext fingerprints, the message flow, every score, stage timings and the error measurements below.

## Error diagnostics

Every match re-runs the pipeline for the best-scoring template one stage at a time, jointly decrypts each intermediate ciphertext and compares it with the FP64 value of the same stage. Each row is the error accumulated up to that stage.

![Measured error per stage](docs/images/error-stages.png)

With one multiplication the final error stays near 1e-11, far below the margin between the best score and the threshold. Early rows are dominated by the noise added during the diagnostic decryption, because fresh ciphertexts have a small scale. The official OpenFHE precision estimate is shown separately in the same tab. Both run outside the core timers. [Units and limitations](docs/ckks-precision.md).

![Protocol tab](docs/images/protocol.png)

## Cryptographic path

A alone calls `KeyGen()`. Every other party calls `MultipartyKeyGen(pk_A, false, true)` with the same `pk_A`. Public-key, key-switch, EvalMult, EvalSum (layout none) and rotation-key (horizontal) contributions are combined by balanced binary trees. No joint secret key is constructed.

Scores are decrypted with A's `MultipartyDecryptLead`, the other parties' `MultipartyDecryptMain`, and `MultipartyDecryptFusion` with N shares per result ciphertext. All N parties are required. No bootstrapping is used.

| Setting | Value |
| --- | --- |
| Library | OpenFHE 1.6.1 |
| Embedding | 512D unit vectors, InsightFace `buffalo_sc` by default |
| Multiplicative depth / scaling | 3 / 50 bits |
| Security / ring dimension | `HEStd_128_classic` / 16384 |
| Slots | 512 (none), 8192 (horizontal, vertical) |
| Default threshold / numerical tolerance | 0.5 / `1e-4` |

The 0.5 threshold is an arbitrary demo policy, not a calibrated operating point.

## Evaluation

`./testbench/run.sh` runs the pipeline on real face embeddings and reports accuracy, CKKS error and latency. Results below are from 2026-12-10 on LFW: 1084 people with two usable photos each, first photo enrolled, second queried, `buffalo_sc`, 3 companies. Full tables are in [testbench/RESULTS.md](testbench/RESULTS.md).

Accuracy over all pairs (1,084 genuine, 1,173,972 impostor), on plaintext scores:

| θ | Same person rejected (FNMR) | Different person accepted (FMR) |
| ---: | ---: | ---: |
| 0.35 | 1.75% | 0.0003% (3 pairs) |
| 0.40 | 4.34% | 0 pairs |
| 0.50 (demo default) | 13.65% | 0 pairs |

Gate decision, CKKS error and core latency by gallery size (plaintext query, median ms):

| People | Enrolled denied (FNIR) | Outsider passed (FPIR) | Min margin to θ | Max CKKS error | none | horizontal | vertical |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 10.0% | 0% | 1.8e-02 | 2.1e-11 | 1045 | 390 | 1325 |
| 100 | 8.0% | 0% | 3.1e-03 | 3.6e-11 | 10014 | 1170 | 1331 |
| 1000 | 13.3% | 0% | 3.6e-04 | 3.7e-11 | — | 8213 | 1337 |

- CKKS changed no decision in 130 encrypted queries. The closest best score to θ was 3.6e-04 away, about 10^7 times the largest CKKS error.
- At θ = 0.5 the model itself rejects roughly one enrolled person in seven on this dataset; no outsider passed. The threshold sweep above shows the trade-off.
- The horizontal layout costs about 0.13 s per 16 people. The vertical layout stays near 1.3 s regardless of gallery size and overtakes horizontal at around 100 people, but pays about 19 s of re-encryption whenever the gallery changes.
- An encrypted query is about 8 to 10% slower than a plaintext query in every layout, with the same error.

Latency is sequential and single-process with no network cost, and varies with machine state. θ was not tuned on a held-out set, and people whose photos lack exactly one detected face are excluded.

## Setup

Verified on Ubuntu 22.04 / WSL2, GCC 11.4, CMake 3.22, Python 3.10.

```bash
# OpenFHE 1.6.1 and nlohmann_json into a project-local prefix (no sudo)
P=$PWD/build/openfhe-install
git clone --depth 1 --branch v1.6.1 https://github.com/openfheorg/openfhe-development.git build/openfhe-src
cmake -S build/openfhe-src -B build/openfhe-build -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=$P \
  -DBUILD_UNITTESTS=OFF -DBUILD_EXAMPLES=OFF -DBUILD_BENCHMARKS=OFF
cmake --build build/openfhe-build -j8 && cmake --install build/openfhe-build
git clone --depth 1 --branch v3.11.2 https://github.com/nlohmann/json.git build/nlohmann-src
cmake -S build/nlohmann-src -B build/nlohmann-build -DJSON_BuildTests=OFF -DCMAKE_INSTALL_PREFIX=$P
cmake --install build/nlohmann-build

# Python environment and face model
/usr/bin/python3.10 -m venv .venv
.venv/bin/pip install -r requirements-arcface-lock.txt
/usr/bin/python3.10 scripts/prepare_research_demo.py

# Project
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH=$P
cmake --build build --parallel 4
```

LFW is optional (about 180 MB):

```bash
mkdir -p local/lfw && curl -L -o local/lfw/lfw.tgz https://ndownloader.figshare.com/files/5976018
tar xzf local/lfw/lfw.tgz -C local/lfw
```

The InsightFace pretrained models are for non-commercial research only. See [ArcFace setup and benchmark record](docs/arcface-benchmark.md).

## Validation

```bash
MPLCONFIGDIR=/tmp/mphe-matplotlib NO_ALBUMENTATIONS_UPDATE=1 \
  .venv/bin/python -m unittest discover -s tests -v
for t in tests/*.cjs; do node "$t"; done    # Node 16 or newer

OMP_NUM_THREADS=2 ./build/mpckks_membership --parties 3
OMP_NUM_THREADS=2 ./build/mpckks_membership --benchmark --parties 8 --threshold 0.7
```

24 Python tests and 5 Node tests cover worker reuse, enrollment add/remove, restart recovery, threshold changes, real ArcFace input, the three packing layouts with their error stages, and log export. The `--benchmark` CLI compares FP64, single-key CKKS and N-of-N CKKS on the unpacked circuit.

## Research scope

This is a single-process research simulator, not a deployed private Gate.

- Numeric scores are revealed after Fusion and compared with the threshold in plaintext. Encrypted comparison and a one-bit output are not implemented.
- One C++ worker holds every secret-key share and the plaintext vectors used for FP64 validation. The Python server holds enrollment photos and embeddings. Role views in the UI are explanatory, not access control.
- Decryption is N-of-N. OpenFHE 1.6.1 CKKS has no t-of-N mode.
- Company join/leave rekeying, computation integrity proofs and distributed execution are out of scope.
- Photos, models, embeddings, keys and logs stay under `local/` and out of Git.

## Documents

- [Demo guide](docs/demo-guide.md)
- [CKKS precision and error diagnostics](docs/ckks-precision.md)
- [Evaluation testbench](testbench/README.md)
- [ArcFace setup and benchmark record](docs/arcface-benchmark.md)
- [Threshold output and DB validation design notes](docs/threshold-output-and-db-validation.md)
