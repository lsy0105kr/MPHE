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

It asks for the HTTP port (default 8765), builds incrementally and starts the server. Open http://localhost:8765 in Windows Chrome or Edge. Ctrl+C stops the server and the C++ worker.

```bash
./demo.sh --port 8766
./demo.sh --non-interactive --no-build
./demo.sh --non-interactive --check    # validate prerequisites only
```

Everything else (company count, threshold, packing layout, query encryption) is set in the web UI. The UI text is Korean; labels below are given as they appear on screen.

## Demo workflow

1. **카메라 시작** starts the camera.
2. Pick a company, type an employee label, press **등록** (enroll).
3. Press **매칭** (match). The Gate passes the frame if the highest CKKS score is at least the threshold.
4. Change the threshold and press **적용**. Keys and stored ciphertexts are reused.
5. Delete an employee in the **등록 관리** tab, or remove the JPG under `local/enrollments/`.

The left panel (**설정**) holds the threshold, the run settings, dataset controls and log export. The tabs at the bottom are 프로토콜 (protocol), 성능 (speed), 오차·진단 (error and diagnostics), 등록 관리 (enrollments) and 설정 메모 (setup notes). See the [demo guide](docs/demo-guide.md) for details.

## Run settings

**실행 설정** in the settings panel is collapsed by default. Expanded, it has a switch for query encryption and, behind an **적용** button, the packing layout and the company count.

<img src="docs/images/run-settings.png" alt="Run settings expanded" width="320">

| Setting | Default | When changed |
| --- | --- | --- |
| 질의 암호화 (encrypt the query) | on | applies from the next match |
| 패킹 (packing layout) | horizontal | worker restart, new joint keys, gallery re-encrypted |
| 회사 수 (company count) | 3 | worker restart, new joint keys |

With query encryption on, the Gate encrypts the camera embedding under the joint public key before matching, so it could come from a camera the Gate does not control. With it off, the Gate multiplies the plaintext embedding into the encrypted database.

Packing layouts (one ciphertext has 8192 slots, enough for 16 embeddings):

| Layout | Database | Query circuit | Result ciphertexts |
| --- | --- | --- | --- |
| none | one person per ciphertext | 1 multiplication, 9 rotations per person | one per person |
| horizontal | 16 people per ciphertext, per company | per block: 1 multiplication, 9 rotations, slot mask | people / 16 |
| vertical | ciphertext k holds coordinate k of everyone (512 ciphertexts) | 512 scalar multiplications; an encrypted query needs 512 query ciphertexts | 1 |
| diagonal | HyDia: ciphertext i holds the i-th diagonal of each 512×512 block (512 ciphertexts) | query rotated 511 times, 512 multiplications, 1 relinearization | 1 |

After the block sums of the horizontal layout, slots other than 0, 512, 1024, ... still hold partial sums; a plaintext mask zeroes them before decryption. When an employee is added, the horizontal layout re-encrypts only the block that changed, while the vertical and diagonal layouts re-encrypt their 512 ciphertexts. The diagonal layout follows [HyDia](https://petsymposium.org/popets/2025/popets-2025-0146.pdf) (PoPETs 2025) but rotates by one slot repeatedly with a single joint rotation key instead of using 511 keys.

## Datasets and log export

The settings panel can enroll LFW identities (a count per company) and the SOR lab member photos (one team per company), and remove them again. Embeddings are cached under `local/` after the first extraction.

**로그 저장 (.md)** writes the session to `local/logs/`: settings, enrollments with plaintext previews and ciphertext fingerprints, the message flow, every score, stage timings and the error measurements below.

## Error diagnostics

Every match re-runs the pipeline for the best-scoring template one stage at a time, jointly decrypts each intermediate ciphertext and compares it with the FP64 value of the same stage. Each row is the error accumulated up to that stage. All four layouts and both query paths are instrumented.

![Measured error per stage](docs/images/error-stages.png)

With one multiplication the final error stays near 1e-11, far below the margin between the best score and the threshold. Early rows are dominated by the noise added during the diagnostic decryption, because fresh ciphertexts have a small scale. The official OpenFHE precision estimate is shown separately in the same tab. Both run outside the core timers. [Units and limitations](docs/ckks-precision.md).

![Protocol tab](docs/images/protocol.png)

## Cryptographic path

A alone calls `KeyGen()`. Every other party calls `MultipartyKeyGen(pk_A, false, true)` with the same `pk_A`. Public-key, key-switch, EvalMult, EvalSum (layout none) and rotation-key (horizontal, diagonal) contributions are combined by balanced binary trees. No joint secret key is constructed.

Scores are decrypted with A's `MultipartyDecryptLead`, the other parties' `MultipartyDecryptMain`, and `MultipartyDecryptFusion` with N shares per result ciphertext. All N parties are required. No bootstrapping is used.

| Setting | Value |
| --- | --- |
| Library | OpenFHE 1.6.1 |
| Embedding | 512D unit vectors, InsightFace `buffalo_sc` |
| Multiplicative depth / scaling | 3 / 50 bits |
| Security / ring dimension | `HEStd_128_classic` / 16384 |
| Slots | 512 (none), 8192 (horizontal, vertical, diagonal) |
| Default threshold / numerical tolerance | 0.5 / `1e-4` |

## Testbench results

`./testbench/run.sh` runs the pipeline on real face embeddings and writes two tables. Results below are from 2026-12-11 on LFW (1084 people with two usable photos, first enrolled, second queried, 3 companies). Method and full tables: [testbench/README.md](testbench/README.md), [testbench/RESULTS.md](testbench/RESULTS.md).

### Experimental setup

All measurements were taken on 11 December 2026 on a single machine under the following configuration.

| Component | Specification |
| --- | --- |
| Processor | Intel Core Ultra 7 155H (16 cores, 22 threads) |
| Memory | 12 GB allocated to WSL2, 4 GB swap |
| Operating system | Ubuntu 22.04.5 LTS under WSL2 (Linux kernel 6.18.58.1) on Windows 11 (build 26300) |
| Compiler and build | GCC 11.4.0, CMake 3.22.1, Release configuration |
| Libraries | OpenFHE 1.6.1, Python 3.10.12, ONNX Runtime 1.20.1, InsightFace 0.7.3 |
| Parallelism | OpenMP restricted to two threads (`OMP_NUM_THREADS=2`) |
| Execution model | Single process; all parties are executed sequentially; no network communication |

### Results

**Table 1.** Median query latency in ms (CKKS core) by people per company:

| Layout | Query | 1 | 8 | 16 | 17 | 32 | 64 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| none | encrypted | 345 | 2628 | 5070 | 5409 | 10192 | 20359 |
| none | plaintext | 305 | 2381 | 4636 | 4917 | 9256 | 18613 |
| horizontal | encrypted | 429 | 430 | 418 | 814 | 829 | 1641 |
| horizontal | plaintext | 392 | 386 | 384 | 740 | 765 | 1540 |
| vertical | encrypted | 8871 | 8784 | 8679 | 8688 | 8510 | 8620 |
| vertical | plaintext | 1299 | 1282 | 1273 | 1262 | 1261 | 1277 |
| diagonal | encrypted | 7377 | 7408 | 7301 | 7352 | 7374 | 7391 |
| diagonal | plaintext | 2621 | 2616 | 2610 | 2610 | 2620 | 2612 |

At 64 people per company (192 in total):

| Layout | Result ciphertexts | Enrollment change ms | Max CKKS error |
| --- | ---: | ---: | ---: |
| none | 192 | 12 | 1.1e-11 |
| horizontal | 12 | 72 | 2.7e-11 |
| vertical | 1 | 18313 | 3.6e-11 |
| diagonal | 1 | 17883 | 4.1e-11 |

- One ciphertext per person grows linearly, about 0.1 s per person. The horizontal layout is flat up to 16 people per company and doubles at the 17th.
- The vertical and diagonal layouts do not depend on the gallery size and return one result ciphertext, but an enrollment change costs about 18 s against tens of milliseconds for horizontal.
- Encrypting the query costs 7 to 13% with the none and horizontal layouts, 2.8x with diagonal and 6.8x with vertical, which then needs 512 query ciphertexts.
- The largest CKKS error over all 48 configurations was 4.4e-11, and no decision differed from the unencrypted computation.

**Table 2.** Threshold rules. θ is chosen on one half of the people and applied to the other half (542 people; 542 genuine and 293,222 impostor pairs; gate with 192 enrolled and 192 outside people). All scores come from the encrypted pipeline. Parentheses give the count over the number of trials.

| Rule | θ | FMR | FNMR | FNIR | FPIR |
| --- | ---: | ---: | ---: | ---: | ---: |
| Demo default | 0.500 | 0% (0 / 293222) | 11.44% (62 / 542) | 10.42% (20 / 192) | 0% (0 / 192) |
| Equal error rate on dev | 0.172 | 0.9061% (2657 / 293222) | 0.18% (1 / 542) | 0% (0 / 192) | 80.21% (154 / 192) |
| FMR = 1% on dev | 0.170 | 0.9713% (2848 / 293222) | 0.18% (1 / 542) | 0% (0 / 192) | 81.77% (157 / 192) |
| FMR = 0.1% on dev | 0.231 | 0.1095% (321 / 293222) | 0.18% (1 / 542) | 0% (0 / 192) | 13.02% (25 / 192) |
| FMR = 0.01% on dev | 0.293 | 0.0061% (18 / 293222) | 0.74% (4 / 542) | 1.04% (2 / 192) | 0% (0 / 192) |
| Above every dev impostor score | 0.359 | 0% (0 / 293222) | 1.48% (8 / 542) | 1.04% (2 / 192) | 0% (0 / 192) |
| Same, plus 0.05 | 0.409 | 0% (0 / 293222) | 4.06% (22 / 542) | 3.65% (7 / 192) | 0% (0 / 192) |

FMR and FNMR are 1:1 rates over all pairs; FNIR is an enrolled person denied by the gate and FPIR a person outside the gallery passing it. A threshold that looks safe in 1:1 terms is not safe at the gate: FMR 0.1% lets 13% of outsiders through a gallery of 192. The demo default of 0.5 passes no outsider but denies about one enrolled person in ten on this dataset; 0.36 to 0.41 keeps FPIR at zero here with far fewer denials.

Latency is sequential and single-process with no network cost. People whose photos lack exactly one detected face are excluded, which favours cleaner images.

## Setup

The instructions below were verified in the environment listed under [Experimental setup](#experimental-setup).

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

The InsightFace pretrained models are for non-commercial research only.

## Validation

```bash
MPLCONFIGDIR=/tmp/mphe-matplotlib NO_ALBUMENTATIONS_UPDATE=1 \
  .venv/bin/python -m unittest discover -s tests -v
for t in tests/*.cjs; do node "$t"; done    # Node 16 or newer
```

25 Python tests and 5 Node tests cover worker reuse, enrollment add/remove, restart recovery, threshold changes, real ArcFace input, the four packing layouts with both query paths and their error stages, block-level re-encryption, the launcher, log export and the testbench arithmetic.

### Dynamic company membership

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

## Research scope

This is a single-process research simulator, not a deployed private Gate.

- Numeric scores are revealed after Fusion and compared with the threshold in plaintext. Encrypted comparison and a one-bit output are not implemented.
- One C++ worker holds every secret-key share and the plaintext vectors used for FP64 validation. The Python server holds enrollment photos and embeddings. Role views in the UI are explanatory, not access control.
- With query encryption on, the worker itself encrypts the query; a separate camera party is not modelled.
- Decryption is N-of-N. OpenFHE 1.6.1 CKKS has no t-of-N mode.
- Company join/leave rekeying is available in the worker's dynamic mode. The webcam UI still uses the original static mode. Computation integrity proofs and distributed execution are out of scope.
- Photos, models, embeddings, keys and logs stay under `local/` and out of Git.

## Documents

- [Demo guide](docs/demo-guide.md)
- [Testbench](testbench/README.md) and [results](testbench/RESULTS.md)
- [CKKS precision and error diagnostics](docs/ckks-precision.md)
- [Threshold output and DB validation design notes](docs/threshold-output-and-db-validation.md)
- [Presentation slides](docs/slides/MPHE-v5.pptx)
