# Query latency results

- Date: 2026-12-09 17:43
- Companies (key shares): 3, all people enrolled in company A
- CKKS: ring dimension 16384, depth 3, scale 50 bits, 512 slots, one ciphertext per person
- Median of 5 queries per cell; joint key setup 673 ms (not included below)
- Machine: 22 logical CPUs, worker limited to OMP_NUM_THREADS=2, single process, sequential, no network
- Core time = query encode/encrypt + matching + all-party partial decryption + Fusion + decision. Face extraction is excluded.

## 1. Plaintext query vs encrypted query

| People | Enc(q) × Enc(x) core ms | plain q × Enc(x) core ms | Saved ms | plain / cipher | FP64 µs |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 125.1 | 107.8 | 17.3 | 0.86 | 1.16 |
| 10 | 1126.2 | 1035.2 | 91.0 | 0.92 | 10.42 |
| 100 | 11391.6 | 10357.4 | 1034.2 | 0.91 | 108.78 |

## 2. Latency by number of people

| People | Mode | Core ms | Per person ms | Query prep ms | Matching ms | Partial decrypt ms | Fusion ms |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | Enc(q) × Enc(x) | 125.1 | 125.1 | 12.13 | 64.2 | 38.0 | 9.8 |
| 1 | plain q × Enc(x) | 107.8 | 107.8 | 1.30 | 59.5 | 39.0 | 9.7 |
| 10 | Enc(q) × Enc(x) | 1126.2 | 112.6 | 10.73 | 637.0 | 380.5 | 92.0 |
| 10 | plain q × Enc(x) | 1035.2 | 103.5 | 1.29 | 567.2 | 379.3 | 90.1 |
| 100 | Enc(q) × Enc(x) | 11391.6 | 113.9 | 13.33 | 6644.8 | 3870.4 | 918.8 |
| 100 | plain q × Enc(x) | 10357.4 | 103.6 | 1.35 | 5548.9 | 3910.8 | 894.3 |

## 3. Correctness check

| People | Mode | Best score | Decision | Max abs error vs FP64 | Agrees with FP64 |
| ---: | --- | ---: | --- | ---: | --- |
| 1 | Enc(q) × Enc(x) | 0.779075 | PASS | 4.06e-12 | yes |
| 1 | plain q × Enc(x) | 0.779075 | PASS | 3.18e-12 | yes |
| 10 | Enc(q) × Enc(x) | 0.779075 | PASS | 6.66e-12 | yes |
| 10 | plain q × Enc(x) | 0.779075 | PASS | 2.96e-12 | yes |
| 100 | Enc(q) × Enc(x) | 0.779075 | PASS | 1.09e-11 | yes |
| 100 | plain q × Enc(x) | 0.779075 | PASS | 5.31e-12 | yes |

Query prep is encode + encrypt for the encrypted query and encode only for the plaintext query. These are local single-run medians, not throughput statistics.
