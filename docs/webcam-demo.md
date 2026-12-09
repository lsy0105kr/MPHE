# MPHE · 12/14 Demo — guide

Demo date: 2026-12-14. Last updated: 2026-12-09.

```bash
./demo.sh
# Or, without prompts:
./demo.sh --non-interactive --parties 8 --threshold 0.5
```

Open **http://localhost:8765** in Windows Chrome/Edge. Existing enrollment photos and embeddings stay in `local/enrollments/`. The webcam remains browser-side.

## Controls

- **View**: Research observer, Gate, or a company. Companies occupy one horizontal, scrollable row; Gate has a separate full-width row below.
- **Camera**: choose a device, enroll an employee, or **Match frame**. No expected/registered label is required.
- **Threshold → Apply**: change τ in `[-1,1]`. Gate decides **PASS iff max CKKS score ≥ τ**. No keys or stored ciphertexts change. The new value survives worker restart; restarting the Python server uses its CLI value (default 0.5).
- **Manage enrollments**: delete an employee, or delete their saved JPG directly. Future queries exclude them. Key regeneration is unnecessary.
- **Speed comparison**: FP64 compare/decide versus full CKKS query encryption/match/decrypt/decide for the same captured embedding. Core and common-extraction costs are separated.
- **Research diagnostics**: plaintext preview, actual ciphertext residue samples, FP64 reference, decoded CKKS score, and absolute error. This panel is hidden in Gate/company views. Timings and implementation notes are collapsed by default.

Expected labels were evaluation metadata, never an input to the decision. They remain available in offline `--benchmark` datasets, whose accuracy experiments need ground truth. Live matching does not request or return them. FP64 validation does not gate the CKKS decision: a diagnostic discrepancy is shown only to the observer. In particular, thresholds extremely close to a score can expose a FP64/CKKS decision difference even with a tiny absolute error.

## Plaintext / ciphertext boundary

The explicit `gate` result object contains only query/worker IDs, threshold, CKKS best score, and PASS/DENY. It contains no employee embedding or FP64 reference. Plaintext and error tables belong to the research observer report and are not added to the Gate component/payload.

**This is a UI/payload distinction, not new process isolation.** The existing Python research server still owns enrollment files/vectors, and C++ keeps plaintext vectors for FP64 verification plus all secret-key shares in one process. Role filters are not authentication. A production private Gate requires separate company processes/trust boundaries; this update does not claim that deployment property. The Gate webcam query is Gate's own plaintext input. Private-key values are never exported.

Cipher samples show four real stored residues from ciphertext component c0, RNS limb 0, with their modulus. These are strings to preserve large integers, and are not decoded CKKS slots. Compare **FP64 reference vs CKKS decoded** to measure error; comparing a raw residue to a plaintext slot is meaningless. FNV fingerprints identify ciphertexts/partial shares for the recorded trace and are not security proofs. Official `MultipartyDecryptFusion` still receives the actual N partial objects.

## More than four companies

The demo worker and comparison CLI accept **N ≥ 2**, with IDs `A…Z, AA, AB…`. Two/three/four were test profiles, not a threshold-FHE algorithm limit. The synthetic legacy profile supports up to 511 companies because its fixed 512D Walsh dataset reserves one pattern for the unknown query; that data limitation does not limit the worker or real-embedding benchmark.

Company membership is fixed per server/worker run. Starting a different N creates new joint keys. Employee add/remove and threshold changes reuse existing keys/ciphertexts. This is not a company join/leave rekeying protocol.

### Bottlenecks

Let N be company count and M be enrolled templates.

- Joint setup has O(N) contributions/combines per key kind. A balanced tree has ceil(log2 N) levels, but this implementation executes all joins sequentially; it does not achieve measured parallel latency.
- Each query has M encrypted inner products and N×M partial decryptions; Fusion collects N shares for each score. All N parties are required, even if some have no employees.
- Key material, temporary contributions, and N×M partial ciphertexts increase memory use. The diagnostics trace also processes N×M share fingerprints. Large galleries increase encrypted matching, partial decryption, trace serialization and local IPC cost.
- Browser company cards scroll horizontally. Plain previews are fetched only for nonempty companies. The server remains sequential, and each worker response has a 120-second timeout. No unbounded scale or distributed/network throughput is claimed.
- Noise/error can increase with N. Configurable N is not a guarantee that every N satisfies the numerical bound; validate the intended size and gallery on the target hardware.

### Actual local measurements

2026-12-09, OpenFHE 1.6.1, CPU, `OMP_NUM_THREADS=2`. Start with one Walsh 512D enrollment; table shows one query. Single-run local values, not statistics or network performance:

| N | Key setup ms | C++ query ms | Partial decrypt ms | Max error over lifecycle checks |
| ---: | ---: | ---: | ---: | ---: |
| 2 | 261.36 | 59.79 | 12.11 | 3.985e-12 |
| 3 | 434.16 | 74.44 | 21.04 | 2.935e-12 |
| 4 | 516.18 | 72.61 | 26.54 | 4.076e-12 |
| 8 | 1042.03 | 110.50 | 55.07 | 6.138e-12 |

At N=8 the partial-decryption stage is a substantial part of query time. These values use one initial enrollment, not one enrollment per company. Adding templates changes the N×M work. The row's C++ time excludes optional observer trace generation; HTTP server time includes that trace and pipe serialization.

## Measurement scope

- Setup: context + joint public/evaluation-key generation, and initial encoding/encryption, reported separately. Restart restores only current registrations with fresh keys and ciphertexts.
- Query: extraction (including current per-request face-model load), query encoding/encryption, encrypted matching, all-party sequential partial decryption, Fusion/score read, FP64 validation, C++ total, and server total.
- `fp64_ms`: all dot products, maximum-score selection and threshold decision.
- `ckks_core_ms`: query encryption through threshold decision, excluding FP64 calculation and observer error/JSON construction. `comparison` contains both timings and decisions.
- `validation_ms`: observer error checks and query/comparison JSON construction.
- `trace_ms`: observer fingerprints/samples, outside the C++ query timer. Local IPC/server totals include diagnostics overhead.
- Server total starts after request JSON is read; it excludes browser capture, HTTP upload/response transfer and final result-file write. Measurements are local and sequential.

## Validation

Build, Python regression/integration tests **17/17**, UI/controller and role-model checks passed. Real runs cover 2/3/4/8-party workers, employee add/delete, direct file deletion, restart/failure recovery, unlabeled matching, and threshold changes that reverse the same query's decision without changing its worker ID, key-generation count or enrollment fingerprints. Invalid thresholds are rejected without resetting the worker. FP64 and CKKS decisions agree and every score stays within `1e-4`; real-face HTTP checks reached max error **5.094e-12**.

The role model also covers a 28-company display. C++ and Python ID conversion agree at Z/AA/AZ/BA/ZZ/AAA boundaries. That is ID/UI validation, not a 28-party cryptographic performance test. Actual cryptographic expansion was tested through N=8. A five-company synthetic CLI profile and eight-company single-key/N-of-N benchmark also passed.

```bash
MPLCONFIGDIR=/tmp/mphe-matplotlib NO_ALBUMENTATIONS_UPDATE=1 \
  .venv/bin/python -m unittest discover -s tests -v
node tests/test_webcam_ui.cjs
node tests/test_protocol_view.cjs
OMP_NUM_THREADS=2 ./build/mpckks_membership --parties 5
OMP_NUM_THREADS=2 ./build/mpckks_membership --benchmark --parties 8 --threshold 0.7
```

A simulated observer-validation mismatch was also injected to verify that it does not change the Gate CKKS decision; it is not a measured numerical failure.

Raw measurements are in ignored `local/webcam/worker-protocol-verification.results.json` and `persistent-http-verification.results.json`; latest log `/tmp/mphe-message-speed-tests.log`. Headless Edge rendering confirmed the compact layout and Gate row. Hardware camera-switch rehearsal still uses the actual demonstration devices.

## Remaining limits and records

N-of-N only; no bootstrapping, full-secret reconstruction, company membership rekeying, private one-bit comparison, distributed execution or calculation proof. CKKS depth 3, 50-bit scaling, 512 slots, and template-per-ciphertext layout remain unchanged. Enrollment deletion affects future search; previous local experiment logs are retained. Concurrent servers modifying the same registry are unsupported.

Earlier detailed timing and protocol notes are retained in [previous guide](webcam-demo-before-ui-refresh.md), [initial demo](webcam-demo-before-worker.md), and [ArcFace benchmark](arcface-benchmark.md). Earlier expected-label controls and 2/3/4-only restrictions describe those earlier versions.


## Launcher and CKKS view

Run `./demo.sh` (or `bash demo.sh`) from a WSL/Linux terminal. It prints `== MPHE DEMO ==` and prompts for N (default 3), threshold (0.5), and HTTP port (8765). Specified command-line values skip the corresponding prompt. Relative execution from another directory is supported; assets and the default registry resolve against the script's repository directory.

Options: `--parties N`, `--threshold X`, `--port P`, `--data-dir PATH`, `--non-interactive`, `--no-build`, `--check`, `--help`. `--check` verifies configuration, Python packages, local model files and build prerequisites without starting or building; port availability is checked only on actual launch. A busy port prompts for an alternate port in interactive mode; non-interactive mode fails explicitly. You can also choose `--port 8766`. No package/model download or automatic process termination occurs. The default launcher builds the C++ target incrementally, then uses exec to keep the server in the foreground; Ctrl+C closes the C++ worker as well.

In **Research observer** view, the speed table compares the same frame, templates and threshold. **Research diagnostics → CKKS · message + error** now shows the scalar calculation and overlaid message/error diagram.

### Understanding the diagram

The two blue input strips are symbolic 512D feature vectors packed in one ciphertext each. `EvalInnerProduct(...,512)` multiplies corresponding positions and sums the 512 products into one encrypted score. It is not allocating one result slot per employee: there is a separate result ciphertext for each employee, and this program consumes its slot 0 after Fusion. Other result positions are not treated as zeros or free registration capacity.

For a selected employee score, `m` is the FP64 reference and `e = CKKS decoded − m`. The blue bar represents the reference message. A translucent red band `m ± |e|` overlaps its boundary, while a red marker shows the actual decoded value `m+e`. This symmetric band is constructed from the observed absolute residual to illustrate overlap; it is **not** a statistical confidence interval, a guaranteed error bound, or the secret CKKS decryption-noise polynomial.

By default the shared horizontal axis is zoomed around `m`, with magnification shown. The message and red band use the same scale. At the actual `[-1,1]` score scale, a ~1e-12 error is correctly almost invisible; there is no artificial minimum-width error fill. Negative/positive errors, zero residual and stale-worker/gallery/policy changes are covered by tests.

The former batch/ring-capacity graphic is moved to **Advanced**. A configured 512-slot batch on a ring allowing 8192 complex slots is a configuration ratio, not physical memory occupancy. Sparse encoding may repeat the batch. Actual level/RNS/scale metadata remain available as text and are not interpreted as a noise budget.

### Measured plain/encrypted speed

Both paths use the same normalized query, current gallery and threshold in one sequential C++ worker; FP64 runs first. Each query performs a real FP64 dot-product/max/decision path and a real CKKS query-encrypt/inner-product/all-party-partial-decrypt/Fusion/max/decision path. Stored joint keys and encrypted registrations are reused.

- Core timers exclude query input parsing, shared ArcFace extraction, initial context/key/gallery setup, FP64-vs-CKKS error checking, JSON construction and diagnostic fingerprints/IPC.
- The complete `worker_query_total_ms` remains the worker request duration including the FP64 baseline and observer validation, before trace generation/output serialization. It is deliberately different from `ckks_core_ms`.
- The UI also reports shared extraction and `extraction + core` for each path. Those sums are not separately timed end-to-end requests.
- FP64 is an intentionally non-private observer baseline. It is not a new production Gate mode, and no employee plaintext is added to the Gate result payload.
- These are single-query warm-data observations. A sub-microsecond FP64 denominator makes timing ratios sensitive to timer/cache effects. No parallel/distributed/network-speed conclusion is drawn.

2026-12-09 actual 3-party measurements:

| Templates | FP64 core µs | CKKS core ms | Shared extraction ms | FP64 + face ms (sum) | CKKS + face ms (sum) |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 0.558 | 73.204 | 193.939 | 193.939 | 267.143 |
| 2 | 0.991 | 123.405 | 187.611 | 187.612 | 311.016 |
| 3 | 1.191 | 201.065 | — | — | — |

The direct restored-gallery row has no face extraction. For interpretation, common face extraction can dominate the end-to-end local computation even when the cryptographic core is much slower than the plain dot product. Raw results include the full `comparison` object in ignored `local/webcam/persistent-http-verification.results.json`.

Build and all **17 Python checks** passed after the timing refactor, including unchanged keys/ciphertexts, FP64/CKKS decisions, stage-time accounting and original failure recovery. Four Node suites cover the controller, role model, message/error zoom and speed-comparison/stale-data behavior. Headless Edge rendered the new diagrams using an actual synthetic OpenFHE measurement. No face images are used in the README diagnostic figure.

```bash
MPLCONFIGDIR=/tmp/mphe-matplotlib NO_ALBUMENTATIONS_UPDATE=1 \
  .venv/bin/python -m unittest discover -s tests -v
node tests/test_ckks_view.cjs
node tests/test_speed_view.cjs
node tests/test_webcam_ui.cjs
node tests/test_protocol_view.cjs
```
