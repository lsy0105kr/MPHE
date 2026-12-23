# Demo guide

Last updated 2026-12-10. For how to start the demo see the [README](../README.md#run). The UI text is Korean; labels are quoted as shown on screen.

## Layout

- **설정** (settings, left): threshold, the collapsed **실행 설정** (run settings), datasets, log export. The first line summarizes the current state, e.g. `패킹 가로 · 암호문 질의 · A 13명 / B 13명 / C 11명`.
- **실행** (run, centre): camera, enroll, match, decision. After a match one line shows query time, final error, gallery size and the number of result ciphertexts.
- Tabs (bottom), one visible at a time:

| Tab | Content |
| --- | --- |
| 프로토콜 | six steps (key setup, enrollment, query, inner product, partial decryption, Fusion), company and Gate cards, message flow, disclosure table |
| 성능 | FP64 vs N-of-N CKKS timing on the same frame |
| 오차·진단 | measured error per stage, official precision estimate, top-10 scores with FP64 and CKKS values |
| 등록 관리 | enrollment list, photos, per-person delete |
| 설정 메모 | worker status, worker restart |

With the view set to Gate or a company, the 성능 and 오차·진단 tabs are empty because they are observer-only.

## Controls

- **등록** needs exactly one detected face in the frame.
- **매칭** passes if the highest CKKS score is at least the threshold. No expected label is involved.
- **임계값 → 적용** changes the threshold in [-1, 1] without touching keys or ciphertexts.
- Next to 매칭, an estimated query time appears when the current layout and gallery size would take 3 seconds or more. It uses fixed per-ciphertext costs measured on one machine.

## Run settings

Click **실행 설정** in the settings panel to expand it. `./demo/run.sh` (from the repository root) itself only takes the port and launcher switches; everything else is set here and returns to the defaults when the server restarts.

![Run settings expanded](images/run-settings.png)

| Control | Default | Effect |
| --- | --- | --- |
| **질의 암호화** (encrypt query), switch | on | Applies from the next match. No restart |
| **패킹** (packing) | 가로 (horizontal) | Applied with **적용**: the worker restarts, joint keys are regenerated and the gallery is encrypted again in that layout |
| **회사 수** (company count) | 3 | Applied with **적용**: new joint keys. Enrollments of companies beyond the new count are hidden, not deleted, and return when the count is raised again |

| Layout | Database | Query circuit | Result ciphertexts | Enrollment change |
| --- | --- | --- | --- | --- |
| 없음 (none) | one person per ciphertext, 512 slots | 1 multiplication, 9 rotations | one per person | one encryption |
| 가로 (horizontal) | 16 people per ciphertext, per company | per block: 1 multiplication, 9 rotations, slot mask | people / 16 | only the block that changed |
| 세로 (vertical) | ciphertext k = coordinate k of everyone | 512 scalar multiplications; with an encrypted query, 512 query ciphertexts and 512 ciphertext multiplications | 1 | all 512 ciphertexts of every company, about 19 s |
| 대각선 (diagonal) | HyDia: ciphertext i = i-th diagonal of each 512×512 block | query rotated 511 times, 512 multiplications | 1 | same as vertical |

- Horizontal blocks contain one company's employees only. The slot mask removes the partial sums left outside slots 0, 512, 1024, ... before decryption.
- Vertical and diagonal ciphertexts are built per company (each fills only its own people's slots) and added by the Gate. After a gallery change they are rebuilt at the next query; this is reported as 패킹 재구성 and excluded from the core time. Both hold at most 8192 people.
- Rough query times at demo scale: horizontal under a second; vertical 1.3 s with a plaintext query and about 9 s encrypted; diagonal about 3 s plaintext and 8 s encrypted. See the [testbench](../../testbench/README.md) for measurements.
- The diagonal layout uses one joint rotate-by-one key applied 511 times instead of HyDia's 511 rotation keys.

## Datasets

**LFW.** Enter a count per company and press **추가**. Identities are assigned in name order without overlap between companies, one photo each. Photos without exactly one detected face are skipped. A new face takes about 0.2 s; progress is printed in the terminal every 50 faces and embeddings are cached in `local/dataset-cache-<model>.json`. The total gallery is capped at 3000. **전체 삭제** in the LFW row removes only LFW enrollments.

**SOR lab.** **추가** in the SOR row maps the teams on the sor.snu.ac.kr Students page to companies in order (Hardware Security → A, Software Security → B, AI Security → C with three companies). Photos and the member list are fetched once into `local/sor/`. These are real people; tell them before showing the demo.

## Log export

**로그 저장 (.md)** writes `local/logs/mphe-log-<time>.md` and also downloads it in the browser. It contains:

1. settings and worker status
2. enrollments: company, label, plaintext `x[0:8]`, ciphertext fingerprint and sample
3. session events
4. query history
5. the last query in full: Gate result, query plaintext and ciphertext, result ciphertexts, message flow, partial decryption shares, all scores, stage timings, measured error stages, precision estimate

The log includes names and parts of embeddings. `local/` is ignored by Git.

## Timing scope

- CKKS core: query encode/encrypt, encrypted matching, all-party partial decryption, Fusion, decision.
- FP64 core: all dot products, max selection, decision. It is a non-private observer baseline and does not control the Gate.
- Both exclude face extraction, key and gallery setup, packing rebuild, diagnostics and JSON/IPC.
- Server total starts after the request JSON is read. It excludes browser capture, upload and the result file write.
- Everything runs sequentially in one process. No parallel-party or network latency is measured.

## Company count

The company count is set in the run settings (2 to 26) with IDs `A…Z`. Changing it regenerates the joint keys. Cryptographic runs were checked through N = 8. Partial decryption happens N times per result ciphertext, and companies without employees still take part.

2026-12-09, layout none, one enrollment, one query, single run:

| N | Key setup ms | C++ query ms | Partial decrypt ms | Max error |
| ---: | ---: | ---: | ---: | ---: |
| 2 | 261 | 60 | 12 | 4.0e-12 |
| 3 | 434 | 74 | 21 | 2.9e-12 |
| 4 | 516 | 73 | 27 | 4.1e-12 |
| 8 | 1042 | 111 | 55 | 6.1e-12 |

## Known limits

- The server handles one request at a time. During bulk enrollment or a long query the page looks frozen; check the terminal.
- Each query leaves a capture and a result file under `local/webcam/query-*/`. Clean them up after a demo.
- Concurrent servers on the same enrollment folder are unsupported.
- Some server error messages are still English.
- Scores are revealed after decryption. Encrypted comparison and one-bit output are not implemented.
