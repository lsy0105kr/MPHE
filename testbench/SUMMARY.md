# Summary of the testbench results

- Date: 2026-12-11 20:57 for table 1 and the scores of table 2. Table 2 was recomputed from those scores on 2026-12-24, when the source, balance-point and larger-gate columns were added
- Dataset: lfw, 1084 people with two usable photos (first enrolled, second queried). Face model buffalo_sc
- 3 companies holding key shares. Single process, sequential, OMP_NUM_THREADS=2, no network, no face extraction time
- Largest CKKS error in table 1: 4.41e-11. Decisions that differ from the unencrypted computation: 0

## Table 1. Packing layout × query × gallery size

Each cell is measured on up to 20 queries: enrolled people's second photos and people outside the gallery, half each. The encrypted and the plaintext query run back to back for every query. One ciphertext holds 16 people, so the horizontal layout steps up at 17 people per company.

### Query latency (median ms)

| Layout | Query | 1/company | 8/company | 16/company | 17/company | 32/company | 64/company |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| none | encrypted | 345 | 2628 | 5070 | 5409 | 10192 | 20359 |
| none | plaintext | 305 | 2381 | 4636 | 4917 | 9256 | 18613 |
| horizontal | encrypted | 429 | 430 | 418 | 814 | 829 | 1641 |
| horizontal | plaintext | 392 | 386 | 384 | 740 | 765 | 1540 |
| vertical | encrypted | 8871 | 8784 | 8679 | 8688 | 8510 | 8620 |
| vertical | plaintext | 1299 | 1282 | 1273 | 1262 | 1261 | 1277 |
| diagonal | encrypted | 7377 | 7408 | 7301 | 7352 | 7374 | 7391 |
| diagonal | plaintext | 2621 | 2616 | 2610 | 2610 | 2620 | 2612 |

### All measurements

| Layout | Query | People per company | People | Latency ms (min–max) | Result ciphertexts | Enrollment change ms | Max CKKS error |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| none | encrypted | 1 | 3 | 345 (312–370) | 3 | 10.3 | 5.97e-12 |
| none | encrypted | 8 | 24 | 2628 (2542–2859) | 24 | 12.2 | 9.55e-12 |
| none | encrypted | 16 | 48 | 5070 (4967–5216) | 48 | 10.5 | 1.01e-11 |
| none | encrypted | 17 | 51 | 5409 (5312–5490) | 51 | 11.5 | 9.71e-12 |
| none | encrypted | 32 | 96 | 10192 (9950–10775) | 96 | 10.7 | 1.07e-11 |
| none | encrypted | 64 | 192 | 20359 (20081–21176) | 192 | 12.2 | 1.10e-11 |
| none | plaintext | 1 | 3 | 305 (287–341) | 3 | 10.3 | 2.87e-12 |
| none | plaintext | 8 | 24 | 2381 (2319–2638) | 24 | 12.2 | 6.22e-12 |
| none | plaintext | 16 | 48 | 4636 (4535–4718) | 48 | 10.5 | 5.31e-12 |
| none | plaintext | 17 | 51 | 4917 (4791–4999) | 51 | 11.5 | 7.79e-12 |
| none | plaintext | 32 | 96 | 9256 (9108–9696) | 96 | 10.7 | 8.81e-12 |
| none | plaintext | 64 | 192 | 18613 (18241–19398) | 192 | 12.2 | 8.39e-12 |
| horizontal | encrypted | 1 | 3 | 429 (407–461) | 3 | 14.7 | 2.18e-11 |
| horizontal | encrypted | 8 | 24 | 430 (409–456) | 3 | 14.0 | 1.99e-11 |
| horizontal | encrypted | 16 | 48 | 418 (399–465) | 3 | 31.0 | 2.24e-11 |
| horizontal | encrypted | 17 | 51 | 814 (767–856) | 6 | 32.5 | 3.09e-11 |
| horizontal | encrypted | 32 | 96 | 829 (781–898) | 6 | 45.0 | 3.00e-11 |
| horizontal | encrypted | 64 | 192 | 1641 (1577–1742) | 12 | 72.1 | 2.74e-11 |
| horizontal | plaintext | 1 | 3 | 392 (371–436) | 3 | 14.7 | 1.54e-11 |
| horizontal | plaintext | 8 | 24 | 386 (360–412) | 3 | 14.0 | 1.83e-11 |
| horizontal | plaintext | 16 | 48 | 384 (365–433) | 3 | 31.0 | 2.62e-11 |
| horizontal | plaintext | 17 | 51 | 740 (715–869) | 6 | 32.5 | 2.77e-11 |
| horizontal | plaintext | 32 | 96 | 765 (716–800) | 6 | 45.0 | 2.70e-11 |
| horizontal | plaintext | 64 | 192 | 1540 (1465–1647) | 12 | 72.1 | 2.55e-11 |
| vertical | encrypted | 1 | 3 | 8871 (8581–10473) | 1 | 18534 | 1.34e-11 |
| vertical | encrypted | 8 | 24 | 8784 (8441–9052) | 1 | 17598 | 3.34e-11 |
| vertical | encrypted | 16 | 48 | 8679 (8407–8909) | 1 | 18054 | 3.45e-11 |
| vertical | encrypted | 17 | 51 | 8688 (8278–8941) | 1 | 18012 | 3.31e-11 |
| vertical | encrypted | 32 | 96 | 8510 (8336–8762) | 1 | 18300 | 3.14e-11 |
| vertical | encrypted | 64 | 192 | 8620 (8420–8928) | 1 | 18313 | 3.62e-11 |
| vertical | plaintext | 1 | 3 | 1299 (1230–1366) | 1 | 18534 | 2.14e-11 |
| vertical | plaintext | 8 | 24 | 1282 (1221–1417) | 1 | 17598 | 2.47e-11 |
| vertical | plaintext | 16 | 48 | 1273 (1214–1318) | 1 | 18054 | 2.64e-11 |
| vertical | plaintext | 17 | 51 | 1262 (1187–1335) | 1 | 18012 | 3.14e-11 |
| vertical | plaintext | 32 | 96 | 1261 (1216–1325) | 1 | 18300 | 2.62e-11 |
| vertical | plaintext | 64 | 192 | 1277 (1211–1332) | 1 | 18313 | 2.86e-11 |
| diagonal | encrypted | 1 | 3 | 7377 (7192–7591) | 1 | 17765 | 1.89e-11 |
| diagonal | encrypted | 8 | 24 | 7408 (7245–7574) | 1 | 18292 | 3.71e-11 |
| diagonal | encrypted | 16 | 48 | 7301 (7217–7499) | 1 | 17786 | 4.41e-11 |
| diagonal | encrypted | 17 | 51 | 7352 (7197–7780) | 1 | 17712 | 3.10e-11 |
| diagonal | encrypted | 32 | 96 | 7374 (7232–7616) | 1 | 17665 | 3.38e-11 |
| diagonal | encrypted | 64 | 192 | 7391 (7186–7501) | 1 | 17883 | 4.09e-11 |
| diagonal | plaintext | 1 | 3 | 2621 (2530–2680) | 1 | 17765 | 1.47e-11 |
| diagonal | plaintext | 8 | 24 | 2616 (2521–2719) | 1 | 18292 | 2.93e-11 |
| diagonal | plaintext | 16 | 48 | 2610 (2493–2746) | 1 | 17786 | 2.23e-11 |
| diagonal | plaintext | 17 | 51 | 2610 (2494–2693) | 1 | 17712 | 2.45e-11 |
| diagonal | plaintext | 32 | 96 | 2620 (2541–2702) | 1 | 17665 | 2.63e-11 |
| diagonal | plaintext | 64 | 192 | 2612 (2512–2720) | 1 | 17883 | 2.76e-11 |

Latency is the CKKS core time of one query against the whole gallery: query encode/encrypt, encrypted matching, partial decryption by every company, Fusion and the decision. Enrollment change is the encryption time caused by adding one employee to company A. The horizontal layout re-encrypts only the block that changed; the vertical and diagonal layouts re-encrypt all 512 ciphertexts of every company. The vertical layout with an encrypted query needs 512 query ciphertexts, one per coordinate.

## Table 2. Threshold rules

All scores are computed by the encrypted pipeline. People are split in two halves: θ is chosen on the dev half (542 people, 293222 impostor pairs) and applied to the test half (542 people). FMR and FNMR use every test pair (542 genuine, 293222 impostor). FNIR and FPIR use a gate with 192 enrolled test people, queried by those 192 people and by 192 other test people.

| Rule | Used in | θ | FMR | FNMR | FNIR | FPIR | FPIR, 384 enrolled | FPIR, 768 enrolled |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| FMR = 1% on dev | FVC: FMR100 | 0.170 | 0.9713% (2848 / 293222) | 0.18% (1 / 542) | 0.00% (0 / 192) | 81.77% (157 / 192) | 95.83% (368 / 384) | 99.68% (315 / 316) |
| Equal error rate on dev (FNMR = FMR) | FVC: EER | 0.172 | 0.9061% (2657 / 293222) | 0.18% (1 / 542) | 0.00% (0 / 192) | 80.21% (154 / 192) | 93.75% (360 / 384) | 99.68% (315 / 316) |
| FMR = 0.1% on dev | FVC: FMR1000 | 0.231 | 0.1095% (321 / 293222) | 0.18% (1 / 542) | 0.00% (0 / 192) | 13.02% (25 / 192) | 30.47% (117 / 384) | 50.95% (161 / 316) |
| FPIR = FNIR at the 192-person gate | 1:N balance point, chosen on the gate queries | 0.288 | 0.0078% (23 / 293222) | 0.55% (3 / 542) | 0.52% (1 / 192) | 0.52% (1 / 192) | 2.86% (11 / 384) | 6.65% (21 / 316) |
| **FMR = 0.01% on dev** | **FVC: FMR10000; ArcFace on IJB-B and IJB-C (TAR at FAR = 1e-4)** | **0.293** | **0.0061% (18 / 293222)** | **0.74% (4 / 542)** | **1.04% (2 / 192)** | **0.00% (0 / 192)** | **2.08% (8 / 384)** | **5.06% (16 / 316)** |
| Above every dev impostor score | FVC: ZeroFMR | 0.359 | 0.0000% (0 / 293222) | 1.48% (8 / 542) | 1.04% (2 / 192) | 0.00% (0 / 192) | 0.00% (0 / 384) | 0.63% (2 / 316) |
| Above every dev impostor score + 0.05 | — | 0.409 | 0.0000% (0 / 293222) | 4.06% (22 / 542) | 3.65% (7 / 192) | 0.00% (0 / 192) | 0.00% (0 / 384) | 0.00% (0 / 316) |
| Demo default | — | 0.500 | 0.0000% (0 / 293222) | 11.44% (62 / 542) | 10.42% (20 / 192) | 0.00% (0 / 192) | 0.00% (0 / 384) | 0.00% (0 / 316) |

Parentheses give the count over the number of trials. FMR: a different person scores at or above θ. FNMR: the same person scores below θ. FNIR: an enrolled person is denied by the gate. FPIR: a person outside the gallery passes the gate. FNIR and the first FPIR column are for 192 enrolled people. The last columns keep θ and enlarge the gate: test people first, then dev people, with the people left over as outsiders. Rules that need more dev impostor pairs than are available are left out.

The row in bold is the threshold used for the encrypted comparison experiment: a standard 1:1 target that also lets no outsider through the 192-person gate, close to that gate's own balance point. Used in: FVC = Fingerprint Verification Competition indicators (https://biolab.csr.unibo.it/FVCOnGoing); ArcFace = Deng et al., CVPR 2019 (https://arxiv.org/abs/1801.07698).

## Notes

- Latency depends on machine state. Compare configurations within one run.
- People whose photos do not contain exactly one detected face are left out, which favours cleaner images.
- Table 2 scores are computed with the vertical layout and a plaintext query, where one query returns the whole gallery. The other configurations differ from it by at most the CKKS error shown above.

## How tables 1 and 2 are measured

### Table 1

| Axis | Values |
| --- | --- |
| Layout | `none`, `horizontal`, `vertical`, `diagonal` |
| Query | encrypted, plaintext |
| People per company | 1, 8, 16, 17, 32, 64 (three companies) |

One ciphertext has 8192 slots and holds 16 embeddings of 512 dimensions. The sizes straddle that boundary: with the horizontal layout 1, 8 and 16 people per company cost the same, and 17 doubles it, while the unpacked layout grows with every person.

| Column | Meaning |
| --- | --- |
| Latency | CKKS core time of one query against the whole gallery: query encode/encrypt, encrypted matching, partial decryption by every company, Fusion, decision. Median, with min and max |
| Result ciphertexts | ciphertexts the companies must partially decrypt |
| Enrollment change | encryption time caused by adding one employee to company A |
| Max CKKS error | largest difference between a CKKS score and the unencrypted FP64 score |

How a cell is measured:

- The first photo of the first `3 × n` people is enrolled, assigned to companies round-robin.
- Up to 20 queries: the second photos of 10 enrolled people spread over the gallery, and 10 people outside it. With one person per company only 3 enrolled queries exist.
- Each query runs encrypted and as plaintext back to back, so machine drift affects both equally.
- For the enrollment change, one more person is added to company A, the next query pays the re-encryption, and the person is removed again.

Layouts:

| Layout | Database | Query circuit |
| --- | --- | --- |
| `none` | one person per ciphertext | 1 multiplication, 9 rotations per person |
| `horizontal` | 16 people per ciphertext, per company | per block: 1 multiplication, 9 rotations, slot mask |
| `vertical` | ciphertext k = coordinate k of everyone (512 ciphertexts) | 512 scalar multiplications; an encrypted query needs 512 query ciphertexts and 512 ciphertext multiplications |
| `diagonal` | HyDia: ciphertext i = i-th diagonal of each 512×512 block (512 ciphertexts) | query rotated 511 times, 512 multiplications, one relinearization |

The diagonal layout here uses a single joint rotate-by-one key applied 511 times, not HyDia's 511 keys or the BSGS variant.

### Table 2

Every score in this table is produced by the encrypted pipeline: all people are enrolled, each is queried with their second photo, and the scores are jointly decrypted.

- People are split in two halves by index. θ is chosen on the dev half and applied to the test half.
- FMR and FNMR are counted over every pair of test people.
- FNIR and FPIR use a gate with 192 enrolled test people, queried by those 192 people (FNIR) and by 192 other test people (FPIR).

| Rule | How θ is chosen |
| --- | --- |
| Demo default | the `--threshold` value |
| Equal error rate | FNMR = FMR on dev |
| FMR = 1%, 0.1%, 0.01% | the matching quantile of dev impostor scores |
| Above every dev impostor score | just above the highest dev impostor score, and that plus 0.05 |
| FPIR = FNIR at the gate | where the gate's two error rates meet; read off the gate queries themselves, unlike the other rules |

| Metric | Meaning |
| --- | --- |
| FMR | a different person scores at or above θ (1:1) |
| FNMR | the same person scores below θ (1:1) |
| FNIR | an enrolled person is denied by the gate |
| FPIR | a person outside the gallery passes the gate |

FPIR grows with the gallery size; the table reports it for 192 enrolled people, and for gates of 384 and 768 people at the same θ. The `Used in` column names where each criterion is a standard one (FVC indicators, ArcFace on IJB-B and IJB-C). The row in bold is the threshold used for the encrypted comparison experiment.

The scores are computed with the vertical layout and a plaintext query, because one query then returns the whole gallery in a single ciphertext (about 1.3 s per person, 25 min for LFW). The other configurations differ from it only by the CKKS error in table 1, which is far below the distance between any score and θ. The scores are cached in `local/testbench-<dataset>-<model>-ckks.npy`.

### Dataset

A dataset is a folder with one sub-folder per person. The first photo is enrolled and the second is the query; people without two single-face photos are skipped. Embeddings use the demo's face model (`buffalo_sc`) and are cached in `local/testbench-<dataset>-<model>.npz`. The default is LFW under `local/lfw/lfw`.

Scores are decrypted and compared with θ in plaintext; tables 1 and 2 contain no encrypted comparison (experiment 1 measures one).

## Additional measurements

- [Dynamic company membership](RESULTS_dynamic_membership.md) measures company joins and leaves, reuse of registration ciphertexts, and first-query costs.
- [One-bit encrypted membership output](../experiments/exp1_compare_depth/RESULTS.md) measures the cost of returning an encrypted decision bit.
- [16 frames in one query](pack16/RESULTS.md) measures the packing layouts on 1 and 16 frames in a separate single-key program.
- [Embedding extraction](RESULTS_embedding_time.md) measures embedding time separately from the CKKS query timings.

See the [testbench instructions](README.md) for reproduction steps and the [full packing and threshold tables](RESULTS.md) for the recorded measurements.
