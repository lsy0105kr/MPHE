# Demo evaluation · lfw

- Date: 2026-12-10 16:34
- Dataset: lfw, 1084 people with two usable photos (first enrolled, second queried)
- Face model: buffalo_sc. Gate threshold θ = 0.5
- 3 companies, people assigned round-robin. 10 CKKS queries per configuration, half enrolled and half not
- Machine: 22 logical CPUs, worker limited to OMP_NUM_THREADS=2, single process, sequential, no network

## 1. Dataset accuracy and CKKS error

1:1 comparison on plaintext scores: 1084 genuine pairs (mean 0.620), 1173972 impostor pairs (mean 0.007, max 0.361).

| θ | Same person rejected (FNMR) | Different person accepted (FMR) | False matches |
| ---: | ---: | ---: | ---: |
| 0.25 | 0.83% | 0.0460% | 540 |
| 0.30 | 1.20% | 0.0052% | 61 |
| 0.35 | 1.75% | 0.0003% | 3 |
| 0.40 | 4.34% | 0.0000% | 0 |
| 0.45 | 7.47% | 0.0000% | 0 |
| 0.50 ← gate | 13.65% | 0.0000% | 0 |
| 0.55 | 28.04% | 0.0000% | 0 |
| 0.60 | 42.16% | 0.0000% | 0 |

CKKS error over all 130 encrypted queries: maximum 3.70e-11 (horizontal, 1000 people, cipher query). The closest plaintext best score to θ was 3.57e-04 away, 9.7e+06 times the largest error. Decisions changed by CKKS: 0.

## 2. Gallery size

FNIR: an enrolled person is denied. FPIR: a person outside the gallery passes. Both are computed on plaintext scores over every available query; the CKKS columns come from the sampled encrypted queries.

| People | Enrolled queries | Outsider queries | FNIR | FPIR | Min margin to θ | Max CKKS error | CKKS mismatches | none ms | horizontal ms | vertical ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 10 | 1074 | 10.00% | 0.00% | 1.80e-02 | 2.06e-11 | 0 | 1045 | 390 | 1325 |
| 100 | 100 | 984 | 8.00% | 0.00% | 3.13e-03 | 3.58e-11 | 0 | 10014 | 1170 | 1331 |
| 1000 | 1000 | 84 | 13.30% | 0.00% | 3.57e-04 | 3.70e-11 | 0 | — | 8213 | 1337 |

Latency columns are the median CKKS core time with a plaintext query.

## 3. Plaintext query vs encrypted query

| Layout | People | plain q ms | Enc(q) ms | plain / cipher | Max error plain | Max error cipher | Mismatches |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| none | 10 | 1045 | 1152 | 0.91 | 8.19e-12 | 6.22e-12 | 0 |
| none | 100 | 10014 | 10983 | 0.91 | 5.78e-12 | 9.20e-12 | 0 |
| horizontal | 10 | 390 | 433 | 0.90 | 1.99e-11 | 2.06e-11 | 0 |
| horizontal | 100 | 1170 | 1270 | 0.92 | 3.17e-11 | 3.58e-11 | 0 |
| horizontal | 1000 | 8213 | 8847 | 0.93 | 3.18e-11 | 3.70e-11 | 0 |

The two paths are run back to back for each query.

## 4. Horizontal vs vertical packing

| People | Layout | Result ciphertexts | Core ms (min–max) | Matching ms | Partial decrypt ms | Fusion ms | Rebuild ms | Max error |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | horizontal | 3 | 390 (372–409) | 253 | 107 | 26 | 43 | 1.99e-11 |
| 10 | vertical | 1 | 1325 (1298–1413) | 1277 | 37 | 11 | 19489 | 1.65e-11 |
| 100 | horizontal | 9 | 1170 (1141–1197) | 768 | 321 | 75 | 139 | 3.17e-11 |
| 100 | vertical | 1 | 1331 (1306–1373) | 1282 | 35 | 11 | 18888 | 2.51e-11 |
| 1000 | horizontal | 63 | 8213 (8087–8373) | 5444 | 2236 | 533 | 995 | 3.18e-11 |
| 1000 | vertical | 1 | 1337 (1304–1385) | 1291 | 36 | 12 | 19550 | 3.07e-11 |

Plaintext query. Rebuild is the encryption cost at the first query after the gallery changed; it is not part of the core time.

## Notes

- Core time covers query encode/encrypt, encrypted matching, all-party partial decryption, Fusion and the decision. Face detection and embedding are not included.
- θ is not tuned on a separate set of people here; the sweep in section 1 uses the same people it reports on.
- People whose photos do not contain exactly one detected face are left out, which favours cleaner images.
- Latency depends on machine state. Compare layouts within one run rather than across runs.
