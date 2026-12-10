# Demo evaluation · lfw

- Date: 2026-12-10 22:02
- Dataset: lfw, 1084 people with two usable photos (first enrolled, second queried)
- Face model: buffalo_sc. Gate threshold θ = 0.5
- 3 companies, people assigned round-robin. 10 CKKS queries per configuration, half enrolled and half not
- Machine: 22 logical CPUs, worker limited to OMP_NUM_THREADS=2, single process, sequential, no network

## 1. Dataset accuracy and CKKS error

1:1 comparison with no encryption (FP64 dot products): 1084 genuine pairs (mean 0.620), 1173972 impostor pairs (mean 0.007, max 0.361).

Every one of these 1175056 pairs was also scored by the encrypted pipeline: encrypted database, joint decryption, vertical layout. Largest difference from the unencrypted score: 4.12e-11.

| θ | FNMR unencrypted | FNMR CKKS | FMR unencrypted | FMR CKKS | False matches unencrypted / CKKS | Decisions changed |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.25 | 0.83% | 0.83% | 0.0460% | 0.0460% | 540 / 540 | 0 |
| 0.30 | 1.20% | 1.20% | 0.0052% | 0.0052% | 61 / 61 | 0 |
| 0.35 | 1.75% | 1.75% | 0.0003% | 0.0003% | 3 / 3 | 0 |
| 0.40 | 4.34% | 4.34% | 0.0000% | 0.0000% | 0 / 0 | 0 |
| 0.45 | 7.47% | 7.47% | 0.0000% | 0.0000% | 0 / 0 | 0 |
| 0.50 ← gate | 13.65% | 13.65% | 0.0000% | 0.0000% | 0 / 0 | 0 |
| 0.55 | 28.04% | 28.04% | 0.0000% | 0.0000% | 0 / 0 | 0 |
| 0.60 | 42.16% | 42.16% | 0.0000% | 0.0000% | 0 / 0 | 0 |

FNMR: the same person scores below θ. FMR: a different person scores at or above θ. "Decisions changed" counts pairs whose unencrypted and CKKS scores fall on different sides of θ.

Sections 2 to 4 sample 130 encrypted queries across layouts and query paths. Their largest CKKS error was 3.98e-11 (horizontal, 1000 people, plain query). The closest plaintext best score to θ was 3.57e-04 away, 9.0e+06 times the largest error. Decisions changed by CKKS: 0.

## 2. Gallery size

With N enrolled people the gate compares the best of N scores with θ, so its error rates follow from section 1: an outsider passes with probability FPIR = 1 − (1 − FMR)^N, and an enrolled person is denied with probability FNIR ≈ FNMR, independent of N. The table shows that prediction next to the rate counted on unencrypted best scores over every available query.

| People | FNIR predicted | FNIR counted (queries) | FPIR predicted | FPIR counted (queries) | Min margin to θ | Max CKKS error | CKKS mismatches | none ms | horizontal ms | vertical ms |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 13.65% | 10.00% (10) | < 0.003% | 0.00% (1074) | 1.80e-02 | 2.21e-11 | 0 | 1176 | 375 | 1289 |
| 100 | 13.65% | 8.00% (100) | < 0.026% | 0.00% (984) | 3.13e-03 | 2.53e-11 | 0 | 10063 | 1187 | 1352 |
| 1000 | 13.65% | 13.30% (1000) | < 0.255% | 0.00% (84) | 3.57e-04 | 3.98e-11 | 0 | — | 8178 | 1247 |

No impostor pair reached θ in section 1, so the predicted FPIR is an upper bound from the rule of 3 (FMR < 3 / 1173972). Counted rates rest on the number of queries in parentheses; small counts are less reliable than the prediction. CKKS error, mismatches and latency are measured on the sampled encrypted queries; latency is the median CKKS core time with the query sent in the clear.

## 3. Query in the clear vs encrypted query

Both columns use the encrypted database and joint decryption. They differ only in whether the Gate also encrypts its own camera embedding before matching. Section 1 is a different comparison: no encryption at all against the CKKS pipeline.

| Layout | People | q in the clear ms | Enc(q) ms | clear / encrypted | Max error clear | Max error encrypted | Mismatches |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| none | 10 | 1176 | 1285 | 0.91 | 4.10e-12 | 4.82e-12 | 0 |
| none | 100 | 10063 | 10858 | 0.93 | 8.47e-12 | 7.97e-12 | 0 |
| horizontal | 10 | 375 | 421 | 0.89 | 1.95e-11 | 2.21e-11 | 0 |
| horizontal | 100 | 1187 | 1287 | 0.92 | 2.47e-11 | 2.53e-11 | 0 |
| horizontal | 1000 | 8178 | 8753 | 0.93 | 3.98e-11 | 3.27e-11 | 0 |

The two paths are run back to back for each query.

## 4. Horizontal vs vertical packing

| People | Layout | Result ciphertexts | Core ms (min–max) | Matching ms | Partial decrypt ms | Fusion ms | Rebuild ms | Max error |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | horizontal | 3 | 375 (351–398) | 248 | 97 | 26 | 40 | 1.95e-11 |
| 10 | vertical | 1 | 1289 (1256–1386) | 1239 | 36 | 11 | 19106 | 1.45e-11 |
| 100 | horizontal | 9 | 1187 (1114–1263) | 782 | 316 | 81 | 130 | 2.47e-11 |
| 100 | vertical | 1 | 1352 (1268–1432) | 1304 | 36 | 12 | 19434 | 2.43e-11 |
| 1000 | horizontal | 63 | 8178 (7635–8375) | 5369 | 2249 | 551 | 1067 | 3.98e-11 |
| 1000 | vertical | 1 | 1247 (900–1361) | 1203 | 34 | 10 | 19482 | 2.99e-11 |

Query sent in the clear. Rebuild is the encryption cost at the first query after the gallery changed; it is not part of the core time.

## 5. Choosing the threshold

People are split in two halves. θ is chosen on the dev half (542 people, 293222 impostor pairs) by each rule and then applied to the test half (542 people: 542 genuine pairs, 293222 impostor pairs).

| Rule | θ | Same person passed | Different person passed | FNMR | FMR | Passed under CKKS (same / different) | Outsider passes gate of 1000 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Demo default | 0.500 | 480 / 542 | 0 / 293222 | 11.44% | 0.0000% | 480 / 0 | < 1.0% |
| Equal error rate on dev (FNMR = FMR) | 0.172 | 541 / 542 | 2657 / 293222 | 0.18% | 0.9061% | 541 / 2657 | 100.0% |
| FMR = 1% on dev | 0.170 | 541 / 542 | 2848 / 293222 | 0.18% | 0.9713% | 541 / 2848 | 100.0% |
| FMR = 0.1% on dev | 0.231 | 541 / 542 | 321 / 293222 | 0.18% | 0.1095% | 541 / 321 | 66.6% |
| FMR = 0.01% on dev | 0.293 | 538 / 542 | 18 / 293222 | 0.74% | 0.0061% | 538 / 18 | 6.0% |
| Above every dev impostor score | 0.359 | 534 / 542 | 0 / 293222 | 1.48% | 0.0000% | 534 / 0 | < 1.0% |
| Above every dev impostor score + 0.05 margin | 0.409 | 520 / 542 | 0 / 293222 | 4.06% | 0.0000% | 520 / 0 | < 1.0% |

The last column applies FPIR = 1 − (1 − FMR)^1000 to the test FMR, with the rule-of-3 bound when no different person passed. Rules that need more dev impostor pairs than are available are left out.

## Notes

- Core time covers query encode/encrypt, encrypted matching, all-party partial decryption, Fusion and the decision. Face detection and embedding are not included.
- Sections 1 to 4 use every person and the gate threshold given on the command line. Section 5 is the only place where θ is chosen on one set of people and checked on another.
- People whose photos do not contain exactly one detected face are left out, which favours cleaner images.
- Latency depends on machine state. Compare layouts within one run rather than across runs.
