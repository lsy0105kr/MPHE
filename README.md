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

## Message + error, and speed comparison

In **Research observer**, matching a frame runs both reference paths on the same normalized embedding, gallery and threshold. The **Speed comparison** table shows each core time, decision, and the sum of core time plus shared face extraction.

![Reference message/error overlap and same-input FP64/CKKS speed comparison](docs/images/ckks-diagnostics.png)

*Actual OpenFHE measurements with synthetic Walsh vectors, not face data. The image's core times exclude face extraction; example values vary between runs.*

Expand **Research diagnostics → CKKS · message + error**:

- **512 features → one score:** query/template each occupy one ciphertext. Pairwise products are summed, yielding one encrypted similarity score. The program reads slot 0 after Fusion; the other positions are not extra employees or empty enrollment capacity.
- **Message/error overlap:** blue is the FP64 reference `m`; the red band spans `m ± |e|`, where `e = CKKS decoded − m`; the marker shows the actual decoded value. The band is a visual aid, **not a confidence interval or cryptographic noise bound**.
- **Zoom / actual scale:** small errors become visible by zooming the shared horizontal axis around `m`. Both message and error use the same scale, and the magnification is shown. Switch to the actual `[-1,1]` score axis to see why tiny errors cannot be distinguished there.
- **Advanced:** ring capacity/RNS/scale details are collapsed. Capacity is not memory occupancy. Cryptographic noise budget is not measured.

### Plain FP64 vs N-of-N CKKS

FP64 core includes all plain dot products, best-score selection and threshold decision. CKKS core includes query encryption, encrypted matching, all-party partial decryption, Fusion and decision. Both exclude shared face extraction, initial key/gallery setup and observer validation/serialization. The existing keys/ciphertexts are reused.

Example real-face measurements (3 parties, sequential local C++ run, 2026-12-09):

| Templates | FP64 core µs | CKKS core ms | Shared extraction ms | FP64 + face ms (sum) | CKKS + face ms (sum) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 0.558 | 73.204 | 193.939 | 193.939 | 267.143 |
| 2 | 0.991 | 123.405 | 187.611 | 187.612 | 311.016 |
| 3 | 1.191 | 201.065 | — | — | — |

The 3-template row is a restored-gallery direct-worker check, so face extraction is not measured there. These are individual warm-data observations, not throughput statistics. FP64 runs first; its sub-microsecond time and the resulting CKKS/FP64 ratio are sensitive to timer/cache effects. “Face + core” is an arithmetic sum, not a separately measured HTTP request. Neither path includes distributed/network costs.

Plaintext reference values and timing comparison stay in the **research observer report**. The Gate result object contains only IDs, threshold, CKKS best score and PASS/DENY; the FP64 baseline does not control Gate.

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
node tests/test_speed_view.cjs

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
