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

The demo encrypts the query as well: the Gate encrypts its camera embedding under the joint public key before matching (`Enc(q) × Enc(x)`). `--query-mode plain` sends the query in the clear instead (`q × Enc(x)`), which the vertical layout always does. The two paths are compared in the [testbench](testbench/README.md).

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

`./testbench/run.sh` runs the pipeline on real face embeddings. Results below are from 2026-12-10 on LFW: 1084 people with two usable photos each, first photo enrolled, second queried, `buffalo_sc`, 3 companies. Full tables are in [testbench/RESULTS.md](testbench/RESULTS.md).

**No encryption vs CKKS.** All 1,175,056 pairs (1,084 genuine, 1,173,972 impostor) were scored both ways. The largest score difference was 4.1e-11 and no pair changed sides at any threshold, so the error rates are identical:

| θ | FNMR unencrypted | FNMR CKKS | FMR unencrypted | FMR CKKS | Decisions changed |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 0.30 | 1.20% | 1.20% | 0.0052% | 0.0052% | 0 |
| 0.40 | 4.34% | 4.34% | 0% | 0% | 0 |
| 0.50 (demo default) | 13.65% | 13.65% | 0% | 0% | 0 |

FNMR is the share of same-person pairs scoring below θ, FMR the share of different-person pairs at or above θ.

**Gallery size and layout.** CKKS core latency in ms, query sent in the clear:

| People | none | horizontal | vertical | Max CKKS error | Outsider passes gate (predicted) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 1176 | 375 | 1289 | 2.2e-11 | < 0.003% |
| 100 | 10063 | 1187 | 1352 | 2.5e-11 | < 0.026% |
| 1000 | — | 8178 | 1247 | 4.0e-11 | < 0.26% |

The gate's false-pass rate follows from the 1:1 rate as FPIR = 1 − (1 − FMR)^N. No impostor pair reached 0.5, so the last column is a rule-of-3 upper bound. The horizontal layout costs about 0.13 s per 16 people; the vertical layout stays near 1.3 s and overtakes it at around 100 people, but pays about 19 s of re-encryption whenever the gallery changes. Encrypting the query as well is 7 to 9% slower with the same error.

**Choosing θ.** Thresholds picked on one half of the people and applied to the other half (542 people, 293,222 impostor pairs):

| Rule | θ | Same person passed | Different person passed |
| --- | ---: | ---: | ---: |
| Demo default | 0.500 | 480 / 542 | 0 |
| FMR = 0.1% on dev | 0.231 | 541 / 542 | 321 |
| FMR = 0.01% on dev | 0.293 | 538 / 542 | 18 |
| Above every dev impostor score | 0.359 | 534 / 542 | 0 |
| Same, plus 0.05 margin | 0.409 | 520 / 542 | 0 |

The counts are the same under CKKS. At 0.5 the face model rejects about one enrolled person in eight on this dataset; a threshold near 0.36 to 0.41 rejects far fewer and still passed no impostor pair.

Latency is sequential and single-process with no network cost, and varies with machine state. People whose photos lack exactly one detected face are excluded, which favours cleaner images.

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
