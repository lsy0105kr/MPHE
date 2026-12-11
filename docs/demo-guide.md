# Demo guide

Last updated 2026-12-10. For how to start the demo see the [README](../README.md#run). The UI text is Korean; labels are quoted as shown on screen.

## Layout

- **설정** (settings, left): threshold, datasets, log export. The first line summarizes the current state, e.g. `패킹 가로 · 평문 질의 · A 13명 / B 13명 / C 11명`.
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

## Packing

The layout is chosen at launch, e.g. `./demo.sh --packing vertical` (default `horizontal`), and shown in the summary line of the settings panel. Layouts are compared in the [testbench](../testbench/README.md).

| Layout | Database | Query circuit | Result ciphertexts | Limits |
| --- | --- | --- | --- | --- |
| 없음 (none) | one person per ciphertext, 512 slots | 1 multiplication, 9 rotations | one per person | time grows with the gallery |
| 가로 (horizontal) | 16 people per ciphertext, per company | per block: 1 multiplication, 9 rotations, slot mask | people / 16 | needs 9 joint rotation keys |
| 세로 (vertical) | ciphertext k = coordinate k of everyone | 512 scalar multiplications and additions | 1 | plaintext query only, at most 8192 people |

- Horizontal blocks contain one company's employees only. The slot mask removes the partial sums left outside slots 0, 512, 1024, ... before decryption.
- Vertical columns are built per company (each fills only its own people's slots) and added by the Gate. After a gallery change they are rebuilt at the next query: 512 encryptions per non-empty company, about 20 s for three companies. This is reported as 패킹 재구성 and excluded from the core time.
- The demo encrypts the query by default. Start with `--query-mode plain` to send it in the clear; the vertical layout always does. The two paths are compared in the [testbench](../testbench/README.md).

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

`--parties N` accepts N ≥ 2 with IDs `A…Z, AA, AB…`. Membership is fixed for a server run. Cryptographic runs were checked through N = 8. Partial decryption happens N times per result ciphertext, and companies without employees still take part.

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
