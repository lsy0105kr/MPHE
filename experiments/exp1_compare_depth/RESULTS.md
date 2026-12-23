# Experiment 1: depth and parameters for a 1-bit membership output

Machine: WSL2 (12 GB), Intel Core Ultra 7 155H, OMP_NUM_THREADS=2. Timings are single runs on an idle machine; peak memory from /usr/bin/time -v.

The demo reveals n per-person scores. Returning one membership bit needs the comparison and the OR under encryption: inner product (1) + f3 applied k times per person (4k) + OR over people (ceil(log2 B), B = n rounded up to a power of two). Each degree-7 f3 EvalPoly drops 4 levels in OpenFHE 1.6.1, not the 3 of the theoretical count, so depth = 1 + 4k + ceil(log2 n). OpenFHE picks the ring dimension from the depth at 128-bit security.

## Baseline: scores disclosed (k = 0, single key, same binary)

First row is the minimal depth 1; second row uses the parameter depth 3 the demo is built with.

| n | k | delta | depth | level after ip / cmp / OR | ring dim | logQ | eval keys MB | key ms | query ms | peak MB |
| ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 192 | 0 | 50 | 1 | 1 / 1 / 1 | 16384 | 130 | 3 | 12 | 10 | 20 |
| 192 | 0 | 50 | 3 | 1 / 1 / 1 | 16384 | 230 | 4 | 21 | 18 | 26 |

Demo path, measured in the same session (3 parties, horizontal packing, 192 people, encrypted query, threshold decryption, N = 16384, parameter depth 3): median 1.20 s per query over 10 queries (min 1.15, max 1.27), end to end through the worker; setup 0.2 s.

## 1-bit circuit (single key)

| n | k | delta | depth | level after ip / cmp / OR | ring dim | logQ | eval keys MB | key ms | query ms | peak MB |
| ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | 5 | 50 | 25 | 1 / 21 / 25 | 131072 | 1330 | 1050 | 3184 | 12556 | 2041 |
| 16 | 6 | 50 | 29 | 1 / 25 / 29 | 131072 | 1530 | 1230 | 4402 | 23148 | 2407 |
| 16 | 7 | 50 | 33 | 1 / 29 / 33 | 131072 | 1730 | 1380 | 5429 | 30407 | 2726 |
| 192 | 5 | 50 | 29 | 1 / 21 / 29 | 131072 | 1530 | 2214 | 7993 | 20576 | 3397 |
| 192 | 6 | 50 | 33 | 1 / 25 / 33 | 131072 | 1730 | 2484 | 8702 | 30098 | 3806 |
| 192 | 7 | 50 | 37 | 1 / 29 / 37 | 131072 | 1930 | 2754 | 11997 | 39274 | 4263 |
| 1024 | 5 | 50 | 31 | 1 / 21 / 31 | 131072 | 1630 | 2838 | 10381 | 26231 | 4095 |
| 1024 | 6 | 50 | 35 | 1 / 25 / 35 | 131072 | 1830 | 3234 | 13768 | 31687 | 4666 |
| 1024 | 7 | 50 | 39 | 1 / 29 / 39 | 131072 | 2030 | 3498 | 12148 | 38685 | 5083 |
| 16 | 5 | 40 | 25 | 1 / 21 / 25 | 65536 | 1080 | 510 | 1806 | 8703 | 1015 |
| 16 | 6 | 40 | 29 | 1 / 25 / 29 | 65536 | 1240 | 585 | 2072 | 8779 | 1172 |
| 16 | 7 | 40 | 33 | 1 / 29 / 33 | 131072 | 1400 | 1320 | 3652 | 19877 | 2648 |
| 192 | 5 | 40 | 29 | 1 / 21 / 29 | 65536 | 1240 | 1053 | 3125 | 8105 | 1639 |
| 192 | 6 | 40 | 33 | 1 / 25 / 33 | 131072 | 1400 | 2376 | 6967 | 20008 | 3702 |
| 192 | 7 | 40 | 37 | 1 / 29 / 37 | 131072 | 1560 | 2646 | 8826 | 27344 | 4113 |
| 1024 | 5 | 40 | 31 | 1 / 21 / 31 | 131072 | 1320 | 2706 | 9498 | 21341 | 3948 |
| 1024 | 6 | 40 | 35 | 1 / 25 / 35 | 131072 | 1480 | 3102 | 10503 | 28531 | 4516 |
| 1024 | 7 | 40 | 39 | 1 / 29 / 39 | 131072 | 1640 | 3366 | 11188 | 36895 | 4911 |

## Decision check (n=192, k=6, theta=0.293)

On 16 real score rows (cached CKKS scores, half enrolled and half outsider queries), the 1-bit output agreed with the plaintext decision max_i s_i >= theta in 16/16 cases.

## Score margin to theta

| delta | share of queries whose best score is within delta of theta |
| ---: | ---: |
| 0.01 | 1.0% |
| 0.02 | 1.8% |
| 0.05 | 4.9% |
| 0.1 | 26.6% |

## Notes

- The 1-bit circuit is single key; the demo path is 3-party threshold decryption. Compare the 1-bit rows with the k = 0 rows for the circuit cost alone.
- The inner product is simulated by one plaintext multiply and rescale; the packed inner product adds rotations but no depth beyond the 1 counted (horizontal packing adds a mask level).
- Each run is capped at 10 GB of address space so that an oversized config fails alone.
