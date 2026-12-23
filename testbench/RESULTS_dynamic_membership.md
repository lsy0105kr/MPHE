# Dynamic company membership benchmark

- Commit `6542a2aeccf6da31184541a7190dfbfa5d2ad2cb`
- Platform Linux-6.18.58.1-microsoft-standard-WSL2-x86_64-with-glibc2.35, CPU Intel(R) Core(TM) Ultra 7 155H, OMP_NUM_THREADS=2
- 5 independent trials per size and mode, one first query and 5 follow-up queries per stage per trial
- Synthetic normalized 512-dimensional embeddings, horizontal packing, plaintext queries, threshold 0.7.
- The timed query replays B-00 in every stage. An untimed query checks the remaining C enrollment after B is removed.
- Dynamic and static execution order alternates by trial. Static uses a fresh worker for AB, ABC and AC. The same static ABC worker is used before and after C enrollment.

## Membership and enrollment commands

| People/company | Event | Trials | Dynamic RPC median (min–max) ms | Dynamic key setup median ms | Static prep median ms |
| ---: | --- | ---: | ---: | ---: | ---: |
| 16 | Join C | 5 | 151.97 (148.07–184.30) | 141.87 | 358.41 |
| 16 | Enroll C | 5 | 15.35 (12.22–16.91) | — | 13.76 |
| 16 | Leave B | 5 | 44.04 (36.63–56.09) | 43.32 | 268.47 |
| 17 | Join C | 5 | 147.57 (140.54–165.03) | 137.94 | 364.75 |
| 17 | Enroll C | 5 | 15.25 (11.98–21.11) | — | 13.51 |
| 17 | Leave B | 5 | 47.19 (37.03–53.85) | 46.29 | 269.19 |

Static prep measures worker startup plus `init` for a roster change, or the `add_many` RPC for C enrollment. Database packing is charged to the first query.
Join and leave RPC times include the entire request and response. `key_setup_ms` covers roster activation inside the worker, including generation of the joint key and score conversion keys. The join RPC also includes the new company's database key generation.

## Query costs

| People/company | Stage | Mode | First RPC ms | Follow-up RPC ms | First packing ms | First CKKS core ms | Follow-up CKKS core ms | First / follow-up score key switch ms | Score blocks/query |
| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 16 | AB | dynamic | 190.24 | 170.27 | 22.27 | 164.25 | 166.97 | 7.46 / 6.93 | 2 |
| 16 | AB | static | 188.37 | 169.08 | 18.25 | 166.61 | 166.11 | 0.00 / 0.00 | 2 |
| 16 | ABC (C empty) | dynamic | 202.88 | 190.06 | 0.00 | 199.66 | 187.60 | 7.35 / 7.47 | 2 |
| 16 | ABC (C empty) | static | 199.98 | 175.74 | 19.62 | 177.91 | 171.75 | 0.00 / 0.00 | 2 |
| 16 | ABC | dynamic | 312.82 | 284.99 | 9.36 | 299.89 | 281.69 | 10.42 / 10.57 | 3 |
| 16 | ABC | static | 273.93 | 270.09 | 8.89 | 258.78 | 266.20 | 0.00 / 0.00 | 3 |
| 16 | AC | dynamic | 185.55 | 171.14 | 0.00 | 182.41 | 168.68 | 7.00 / 6.95 | 2 |
| 16 | AC | static | 177.91 | 170.09 | 18.54 | 158.40 | 167.84 | 0.00 / 0.00 | 2 |
| 17 | AB | dynamic | 386.22 | 327.54 | 39.87 | 342.26 | 324.21 | 14.13 / 14.00 | 4 |
| 17 | AB | static | 370.54 | 327.98 | 37.17 | 327.03 | 324.89 | 0.00 / 0.00 | 4 |
| 17 | ABC (C empty) | dynamic | 382.07 | 358.54 | 0.00 | 378.42 | 353.60 | 15.10 / 13.47 | 4 |
| 17 | ABC (C empty) | static | 408.86 | 352.77 | 40.02 | 361.29 | 348.43 | 0.00 / 0.00 | 4 |
| 17 | ABC | dynamic | 606.45 | 556.49 | 22.37 | 582.38 | 551.75 | 20.71 / 22.47 | 6 |
| 17 | ABC | static | 536.41 | 530.33 | 17.60 | 515.90 | 525.73 | 0.00 / 0.00 | 6 |
| 17 | AC | dynamic | 339.50 | 341.43 | 0.00 | 335.45 | 337.17 | 15.26 / 13.90 | 4 |
| 17 | AC | static | 391.83 | 316.63 | 40.08 | 348.31 | 313.11 | 0.00 / 0.00 | 4 |

All query cells are medians. RPC includes serialization and IPC. The CKKS core timer includes score key switching and excludes packing, fingerprint verification, and the FP64 reference check.

## Database reuse verified in every trial

| People/company | Dynamic cumulative DB encryptions, AB → ABC (C empty) → ABC → AC |
| ---: | --- |
| 16 | 2 → 2 → 3 → 3 |
| 17 | 4 → 4 → 6 → 6 |

The checks cover serialized fingerprint equality for surviving enrollments, worker identity, joint-key epochs, database encryption counters, and agreement with the expected query decisions.

Raw timings are in `measurements.jsonl`. Actual fingerprints and per-stage checks are in `verification.jsonl`. Worker stderr is in `workers/`.
