# Query latency results

- Date: 2026-12-10 14:00
- Companies (key shares): 3, all people enrolled in company A
- CKKS: ring dimension 16384, depth 3, scale 50 bits
- Median of 5 queries per cell. Joint key setup (not included below): none 1134 ms, horizontal 1081 ms, vertical 354 ms
- Machine: 22 logical CPUs, worker limited to OMP_NUM_THREADS=2, single process, sequential, no network
- Core time = query encode/encrypt + matching + all-party partial decryption + Fusion + decision. Face extraction is excluded.

## 1. Packing layouts (plaintext query)

| People | none ms | horizontal ms | vertical ms | Result ciphertexts (none / horizontal / vertical) |
| ---: | ---: | ---: | ---: | --- |
| 1 | 199.3 | 266.9 | 2996.2 | 1 / 1 / 1 |
| 10 | 1972.7 | 240.2 | 2801.4 | 10 / 1 / 1 |
| 100 | 15455.8 | 1913.0 | 3644.9 | 100 / 7 / 1 |

## 2. Plaintext query vs encrypted query

| Layout | People | Enc(q) × Enc(x) ms | plain q × Enc(x) ms | plain / cipher | FP64 µs |
| --- | ---: | ---: | ---: | ---: | ---: |
| none | 1 | 199.0 | 199.3 | 1.00 | 1.50 |
| none | 10 | 1927.8 | 1972.7 | 1.02 | 11.92 |
| none | 100 | 13795.7 | 15455.8 | 1.12 | 88.03 |
| horizontal | 1 | 322.1 | 266.9 | 0.83 | 1.26 |
| horizontal | 10 | 291.5 | 240.2 | 0.82 | 7.82 |
| horizontal | 100 | 1767.5 | 1913.0 | 1.08 | 92.07 |

## 3. Stage timings

| Layout | People | Query path | Core ms | Per person ms | Query prep ms | Matching ms | Partial decrypt ms | Fusion ms | Packing rebuild ms |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| none | 1 | Enc(q) × Enc(x) | 199.0 | 199.0 | 10.03 | 113.5 | 58.4 | 34.9 | 0 |
| none | 1 | plain q × Enc(x) | 199.3 | 199.3 | 1.29 | 116.1 | 96.2 | 10.8 | 0 |
| none | 10 | Enc(q) × Enc(x) | 1927.8 | 192.8 | 17.19 | 1194.5 | 564.4 | 190.9 | 0 |
| none | 10 | plain q × Enc(x) | 1972.7 | 197.3 | 1.27 | 1105.3 | 592.4 | 215.6 | 0 |
| none | 100 | Enc(q) × Enc(x) | 13795.7 | 138.0 | 13.70 | 8887.9 | 3676.4 | 1324.2 | 0 |
| none | 100 | plain q × Enc(x) | 15455.8 | 154.6 | 1.48 | 9333.0 | 5277.3 | 1595.0 | 0 |
| horizontal | 1 | Enc(q) × Enc(x) | 322.1 | 322.1 | 26.15 | 234.8 | 54.9 | 15.8 | 50 |
| horizontal | 1 | plain q × Enc(x) | 266.9 | 266.9 | 4.06 | 200.0 | 41.4 | 16.5 | 50 |
| horizontal | 10 | Enc(q) × Enc(x) | 291.5 | 29.1 | 12.45 | 196.1 | 55.8 | 13.1 | 13 |
| horizontal | 10 | plain q × Enc(x) | 240.2 | 24.0 | 2.22 | 161.4 | 57.7 | 20.7 | 13 |
| horizontal | 100 | Enc(q) × Enc(x) | 1767.5 | 17.7 | 10.20 | 1354.2 | 321.8 | 105.1 | 128 |
| horizontal | 100 | plain q × Enc(x) | 1913.0 | 19.1 | 2.79 | 1372.5 | 393.0 | 144.7 | 128 |
| vertical | 1 | plain q × Enc(x) | 2996.2 | 2996.2 | 0.00 | 2923.8 | 63.1 | 17.5 | 13723 |
| vertical | 10 | plain q × Enc(x) | 2801.4 | 280.1 | 0.00 | 2716.3 | 54.5 | 19.9 | 11444 |
| vertical | 100 | plain q × Enc(x) | 3644.9 | 36.4 | 0.00 | 3486.8 | 82.9 | 31.0 | 13310 |

## 4. Correctness check

| Layout | People | Query path | Best score | Decision | Max abs error vs FP64 | Agrees with FP64 |
| --- | ---: | --- | ---: | --- | ---: | --- |
| none | 1 | Enc(q) × Enc(x) | 0.779075 | PASS | 3.09e-12 | yes |
| none | 1 | plain q × Enc(x) | 0.779075 | PASS | 1.73e-12 | yes |
| none | 10 | Enc(q) × Enc(x) | 0.779075 | PASS | 4.30e-12 | yes |
| none | 10 | plain q × Enc(x) | 0.779075 | PASS | 4.63e-12 | yes |
| none | 100 | Enc(q) × Enc(x) | 0.779075 | PASS | 1.05e-11 | yes |
| none | 100 | plain q × Enc(x) | 0.779075 | PASS | 6.72e-12 | yes |
| horizontal | 1 | Enc(q) × Enc(x) | 0.779075 | PASS | 2.34e-11 | yes |
| horizontal | 1 | plain q × Enc(x) | 0.779075 | PASS | 1.51e-11 | yes |
| horizontal | 10 | Enc(q) × Enc(x) | 0.779075 | PASS | 1.78e-11 | yes |
| horizontal | 10 | plain q × Enc(x) | 0.779075 | PASS | 2.11e-11 | yes |
| horizontal | 100 | Enc(q) × Enc(x) | 0.779075 | PASS | 2.50e-11 | yes |
| horizontal | 100 | plain q × Enc(x) | 0.779075 | PASS | 2.29e-11 | yes |
| vertical | 1 | plain q × Enc(x) | 0.779075 | PASS | 8.72e-12 | yes |
| vertical | 10 | plain q × Enc(x) | 0.779075 | PASS | 1.77e-11 | yes |
| vertical | 100 | plain q × Enc(x) | 0.779075 | PASS | 1.71e-11 | yes |

Query prep is encode + encrypt for the encrypted query and encode only for the plaintext query. Packing rebuild is the encryption cost paid at the first query after a gallery change and is not part of the core time. The vertical layout supports the plaintext query only. These are local single-run medians, not throughput statistics.
