# MPHE · 12/14 Demo

**2026-12-14 research demo** — webcam facial matching with ArcFace 512D embeddings and OpenFHE **v1.6.1 N-of-N CKKS**.

## Run

Prepare OpenFHE 1.6.1, `nlohmann_json`, the Python environment and local buffalo_sc model using the [setup guide](docs/arcface-benchmark.md). Then run in WSL/Linux:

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

The launcher checks prerequisites, builds incrementally and starts the persistent C++ worker. Open **http://localhost:8765** in Windows Chrome/Edge. An occupied port prompts for another one. **Ctrl+C** stops the server and worker. Dependencies/models are not downloaded automatically.

```bash
./demo.sh --non-interactive --parties 8 --threshold 0.5
./demo.sh --no-build --port 8766
./demo.sh --non-interactive --check  # validate without building or starting
```

![12/14 Demo interface with separate company and Gate rows](docs/images/demo-overview.png)

*Interface captured with an empty registration store. No employee images or biometric data are included.*

## Demo workflow

1. Select a camera and **Start camera**.
2. Select a company, enter an employee label and **Enroll frame**.
3. Capture another frame and **Match frame**. Gate returns **PASS iff the highest CKKS score ≥ threshold**; no expected label is needed.
4. Change **Threshold → Apply** without recreating keys or re-encrypting registrations.
5. Delete an employee in **Manage enrollments** or remove their JPG from `local/enrollments/`. Subsequent queries exclude them.
6. Inspect **Protocol** and **Research diagnostics** for role ownership, actual ciphertext/share fingerprints, FP64 comparison and timings.

Registrations persist across page/server restarts. Each added employee encrypts only their own template; deletion removes the corresponding search entry. On worker restart, fresh joint keys are generated and the current registry is restored. Initial setup and per-query processing times are reported separately.

## What changed

- Persistent C++ worker reuses joint public/evaluation keys and encrypted registrations.
- Configurable **N ≥ 2**, with IDs `A…Z, AA…`; actual cryptographic runs through **N=8** validated.
- Company cards share a horizontal row; **Gate** has its own row. Role views distinguish ownership and disclosure.
- Camera selection, persistent photo previews, incremental enrollment, HTML/file deletion and threshold controls.
- Query/worker IDs and gallery/policy versions prevent stale results after errors, deletion or restart.
- Existing synthetic profiles and the FP64/single-key CKKS/N-of-N **`--benchmark` CLI remain available**.

Company membership is fixed for a server run. Employee changes and policy updates are supported; company join/leave rekeying is a separate research task.

## CKKS diagnostics

Expand **Research diagnostics → CKKS view · Slots / Levels / Error**.

![CKKS logical slots, actual modulus-chain metadata and measured numerical error](docs/images/ckks-diagnostics.png)

*Actual OpenFHE measurements using synthetic Walsh vectors, not face data. The figure is an example run; randomized CKKS values vary.*

- **Slots:** 512 input dimensions map to 512 logical positions. The inner-product score is read from **slot 0**; other output slots are not assumed zero.
- **Batch/ring ratio:** 512 configured positions versus 8192 complex-slot capacity for ring dimension 16384. Sparse encoding can repeat the logical batch; the remainder is not interpreted as physical zeros.
- **Level/RNS/scale:** actual ciphertext metadata, separate from a cryptographic noise estimate.
- **Error:** `abs(CKKS − FP64)` against tolerance **`1e-4`**, shown on linear and log scales. **Cryptographic noise budget is not measured.**

The Gate result object contains only query/worker IDs, threshold, CKKS best score and PASS/DENY. Plaintext/error comparison belongs to the research observer; it does not control the Gate decision.

## Cryptographic path

A alone calls `KeyGen()`. All other parties use the same `pk_A` with `MultipartyKeyGen(pk_A, false, true)`. Public/evaluation contributions are combined by balanced binary trees, carrying odd contributions to the next level. Trees are applied to public-key, EvalSum, key-switch and final EvalMult contributions. Every party calls MultiMultEvalKey only after the complete joint key-switch key is available. Final evaluation-key tags match the joint public key.

The public-key tree uses 2 joins / 2 levels for 3 parties and 3 joins / 2 levels for 4 parties. This is a logical tree depth, not measured parallel latency. The [OpenFHE v1.6.1 five-party example](https://github.com/openfheorg/openfhe-development/blob/v1.6.1/src/pke/examples/threshold-fhe-5p.cpp) is BFV; only its contribution-combination order is referenced.

Each template uses one ciphertext. Queries use **`EvalInnerProduct(..., 512)`**, A's **`MultipartyDecryptLead`**, other parties' **`MultipartyDecryptMain`**, and the official **`MultipartyDecryptFusion`** with N shares per score. No full-secret reconstruction or bootstrapping is used.

| Setting | Value |
| --- | --- |
| Library | OpenFHE 1.6.1 |
| Embedding / logical slots | 512 / 512 |
| Multiplicative depth / scaling parameter | 3 / 50 bits |
| Security / ring dimension | `HEStd_128_classic` / 16384 |
| Default demo threshold / numerical tolerance | 0.5 / `1e-4` |

## Validation and cost

```bash
cmake --build build -j2
MPLCONFIGDIR=/tmp/mphe-matplotlib NO_ALBUMENTATIONS_UPDATE=1 \
  .venv/bin/python -m unittest discover -s tests -v
node tests/test_webcam_ui.cjs
node tests/test_protocol_view.cjs
node tests/test_ckks_view.cjs

OMP_NUM_THREADS=2 ./build/mpckks_membership --parties 3
OMP_NUM_THREADS=2 ./build/mpckks_membership --benchmark --parties 8 --threshold 0.7
```

**17 Python checks** plus the UI/model checks cover persistent reuse, employee add/remove, file deletion, restart/error recovery, threshold changes, real ArcFace input, CKKS metadata, interactive startup and port conflicts. Expected labels remain offline evaluation metadata, not live decision inputs.

Example single-process measurements (2026-12-09, CPU, `OMP_NUM_THREADS=2`, one initial synthetic enrollment):

| Parties | Key setup ms | First C++ query ms | Partial decryption ms | Max error in lifecycle checks |
| ---: | ---: | ---: | ---: | ---: |
| 3 | 344.05 | 60.20 | 18.54 | 3.773e-12 |
| 8 | 925.70 | 93.23 | 49.94 | 6.106e-12 |

These are single-run local measurements, not a throughput benchmark. With N companies and M templates, partial decryption and diagnostic work grow as **N×M**; key setup also grows with N. Balanced-tree level count does not establish parallel speedup in this sequential process. Memory use and the 120-second worker response timeout limit practical scale. All N parties are required. Numerical accuracy must be checked at the intended size.

## Research scope

This is a **single-process research simulator**, not a deployed private Gate. Python can access local enrollment photos/vectors, and the C++ worker currently holds all plaintext vectors for FP64 validation and all secret-key shares. Role filters are explanatory UI, **not authentication or process isolation**. Numerical scores are revealed after Fusion; a private one-bit result, k-of-N decryption, company membership rekeying and calculation-integrity proofs remain future work.

No distributed execution, parallel-party latency or network performance is claimed. Raw photos, models, embeddings, keys and result logs stay out of Git. The two reviewed README images use an empty registry or synthetic data.

- [Demo guide, time boundaries and current limitations](docs/webcam-demo.md)
- [ArcFace/model setup and comparison measurements](docs/arcface-benchmark.md)
- [Threshold output and DB validation design notes](docs/threshold-output-and-db-validation.md)
