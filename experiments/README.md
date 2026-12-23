# Final-report experiments

Setup and main result tables of the seven experiments. Every table, the `results.json` and the figures are in each folder's `RESULTS.md`.

| | Question | Folder |
| --- | --- | --- |
| 1 | What does a 1-bit membership output cost in FHE depth and parameters, against disclosing the scores? | [`exp1_compare_depth`](exp1_compare_depth/RESULTS.md) |
| 2 | How easily are templates reconstructed from disclosed scores (2a), and from a 1-bit answer (2b)? | [`exp2_attack_queries`](exp2_attack_queries/RESULTS.md) |
| 3 | Can the 1-bit attack be detected by counting queries near the threshold? | [`exp3_nearband`](exp3_nearband/RESULTS.md) |
| 4 | How much do a mask, sunglasses or a hat lower the genuine score? | [`exp4_occlusion`](exp4_occlusion/RESULTS.md) |
| 5 | How do pose and a change of video affect single-frame matching? | [`exp5_ytf_pose`](exp5_ytf_pose/RESULTS.md) |
| 6 | Does a 16-frame burst do better than a single frame? | [`exp6_ytf_burst`](exp6_ytf_burst/RESULTS.md) |
| 7 | Which rule should combine the 16 frames? | [`exp7_ytf_rules`](exp7_ytf_rules/RESULTS.md) |

## Setup

| Item | Value |
| --- | --- |
| Run date | 23 December 2026, all experiments rerun from scratch in one session |
| Machine | Intel Core Ultra 7 155H, WSL2 with a 12 GB memory limit |
| Library | OpenFHE 1.6.1, CKKS, 128-bit security (`HEStd_128_classic`) |
| Parallelism | `OMP_NUM_THREADS=2` for every timed run, nothing else running |
| Face model | InsightFace `buffalo_sc`, 512-D, L2-normalised; a photo counts only when exactly one face is detected |
| Thresholds | from the LFW testbench: 0.231 (FMR 0.1%), 0.293 (FMR 0.01%), 0.359 (above every dev impostor score) |
| Data | LFW (experiments 1 to 4), YouTube Faces (5 to 7); kept under `local/`, not in the repository |

Only the time and memory columns of experiments 1 and 2a depend on the machine.

## Experiment 1. Cost of a 1-bit membership output

| Item | Value |
| --- | --- |
| Circuit | inner product (1) + f3 applied k times per person (4k) + OR over people (⌈log₂ n⌉); depth = 1 + 4k + ⌈log₂ n⌉ |
| Sweep | n ∈ {16, 192, 1024}, k ∈ {5, 6, 7}, scaling modulus Δ ∈ {2⁵⁰, 2⁴⁰} |
| Keys | single key; the inner product is simulated by one multiplication |
| Measurement | one run per row under `/usr/bin/time -v` |

Baseline, scores disclosed (k = 0, same binary). Row 1 is the minimal depth, row 2 the demo's parameter depth:

| n | k | delta | depth | level after ip / cmp / OR | ring dim | logQ | eval keys MB | key ms | query ms | peak MB |
| ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 192 | 0 | 50 | 1 | 1 / 1 / 1 | 16384 | 130 | 3 | 12 | 10 | 20 |
| 192 | 0 | 50 | 3 | 1 / 1 / 1 | 16384 | 230 | 4 | 21 | 18 | 26 |

Demo path, measured in the same session (3 parties, horizontal packing, 192 people, encrypted query, threshold decryption, N = 16384, parameter depth 3): median 1.20 s per query over 10 queries (min 1.15, max 1.27), end to end through the worker; setup 0.2 s.

1-bit circuit:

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

Decision check at n = 192, k = 6, θ = 0.293: the 1-bit output matched the plaintext decision on 16 of 16 real score rows.

## Experiment 2. Reconstruction attacks

### 2a. Scores disclosed (real encrypted path)

192 people over three companies, horizontal packing, encrypted query, threshold decryption. Queries are the unit vectors e₁ … e₅₁₂.

| People | Queries | Max absolute error | Min cosine | Time |
| ---: | ---: | ---: | ---: | ---: |
| 192 | 512 | 4.49e-11 | 1.0000 | 620.1 s |

### 2b. One bit disclosed (plaintext simulation)

| Item | Value |
| --- | --- |
| Oracle | O(q) = [maxᵢ ⟨q, xᵢ⟩ ≥ θ] |
| Stage 1 | try faces of people outside the gallery until one passes; 1,000 random orders; analytic value 1/FPIR(n) in brackets |
| Stage 2 | binary search of the boundary in 540 directions, 21 queries each, then least squares; up to 20 reconstructions per row |
| cos>=0.99 | share of reconstructions with cosine at least 0.99 to the true template |
| contaminated | share of boundary points whose nearest template is another person's |

| theta | n | stage1 mean (analytic) | passing/cands | stage2 calls | total | cos>=0.99 | contaminated |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0.231 | 1 | 10815 (10816) | 0/10815 | — | — | — | — |
| 0.231 | 3 | 1447 (1545) | 6/10811 | 11340 | 12787 | 100% | 0.0% |
| 0.231 | 10 | 130 (135) | 79/10786 | 11340 | 11470 | 90% | 0.1% |
| 0.231 | 30 | 34 (33) | 326/10681 | 11340 | 11374 | 90% | 0.2% |
| 0.231 | 100 | 9 (9) | 1106/10396 | 11340 | 11349 | 70% | 1.5% |
| 0.231 | 192 | 6 (6) | 1743/10039 | 11340 | 11346 | 30% | 3.5% |
| 0.231 | 500 | 3 (3) | 3110/8326 | 11340 | 11343 | 10% | 16.2% |
| 0.293 | 1 | 10815 (10816) | 0/10815 | — | — | — | — |
| 0.293 | 3 | 5582 (5406) | 1/10811 | 11340 | 16922 | 100% | 0.0% |
| 0.293 | 10 | 1895 (1798) | 5/10786 | 11340 | 13235 | 100% | 0.0% |
| 0.293 | 30 | 463 (445) | 23/10681 | 11340 | 11803 | 100% | 0.0% |
| 0.293 | 100 | 131 (130) | 79/10396 | 11340 | 11471 | 100% | 0.0% |
| 0.293 | 192 | 67 (70) | 143/10039 | 11340 | 11407 | 90% | 0.2% |
| 0.293 | 500 | 23 (23) | 358/8326 | 11340 | 11363 | 85% | 0.5% |
| 0.359 | 1 | 10815 (10816) | 0/10815 | — | — | — | — |
| 0.359 | 3 | 10811 (10812) | 0/10811 | — | — | — | — |
| 0.359 | 10 | 10786 (10787) | 0/10786 | — | — | — | — |
| 0.359 | 30 | 3625 (3561) | 2/10681 | 11340 | 14965 | 100% | 0.0% |
| 0.359 | 100 | 2714 (2599) | 3/10396 | 11340 | 14054 | 100% | 0.0% |
| 0.359 | 192 | 1214 (1255) | 7/10039 | 11340 | 12554 | 100% | 0.0% |
| 0.359 | 500 | 287 (297) | 27/8326 | 11340 | 11627 | 100% | 0.0% |

## Experiment 3. Detecting queries near the threshold

| Method | Extra depth | Why |
| --- | --- | --- |
| A: square then compare | 1 + 4k′ (f3 EvalPoly drops 4 levels, experiment 1) | band gap ~2*gamma*delta′/c is small, so k′ is large (e.g. 9–11); needs a separate OR, overall deeper |
| B: difference of two step functions (recommended) | 0 | z_i = step(s-(theta-gamma)) - step(s-(theta+gamma)); each step shares the main comparison depth 1+4k, counting and epoch accumulation are additions (depth 0), so the total equals the main circuit |

θ = 0.293, gallery of 192. r0 from 384 normal queries, r_att from the 226,800 stage 2 queries of experiment 2b:

| gamma | r0 (normal) | r_att (attack) |
| ---: | ---: | ---: |
| 0.02 | 0.0182 | 0.880 |
| 0.05 | 0.0495 | 0.915 |
| 0.1 | 0.2656 | 0.944 |

Attack queries until the counter exceeds its mean by three standard deviations (192 people passing 4 times a day; reconstruction needs 11,340):

| epoch | gamma | detect-after (queries) |
| --- | ---: | ---: |
| 7 days (Q_e=5376) | 0.02 | 34 |
| 7 days (Q_e=5376) | 0.05 | 53 |
| 7 days (Q_e=5376) | 0.1 | 120 |
| 30 days (Q_e=23040) | 0.02 | 70 |
| 30 days (Q_e=23040) | 0.05 | 111 |
| 30 days (Q_e=23040) | 0.1 | 249 |

## Experiment 4. Occlusion (synthetic, LFW)

| Item | Value |
| --- | --- |
| People | 1,084 LFW people with two photos; template = clean first photo, query = occluded second photo |
| Occlusion | solid shape placed from the five landmarks; normal size and large (1.35 times) |
| FTA | query with no detected face, counted as a rejection in FNMR |

| Condition | Detected | FTA | Genuine mean | Genuine p5 | Drop vs clean | FNMR@0.293 (+FTA) | FMR@0.293 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| clean (baseline) | 1084 | 0 | 0.620 | 0.416 | — | 1.1% | 0.0070% |
| sunglasses (normal) | 1034 | 50 | 0.327 | 0.150 | 0.296 | 40.2% | 0.0020% |
| sunglasses (large) | 741 | 343 | 0.211 | 0.059 | 0.420 | 86.3% | 0.0010% |
| mask (normal) | 1044 | 40 | 0.480 | 0.271 | 0.142 | 10.6% | 0.0044% |
| mask (large) | 909 | 175 | 0.386 | 0.178 | 0.236 | 33.6% | 0.0039% |
| hat (normal) | 1066 | 18 | 0.416 | 0.228 | 0.205 | 15.8% | 0.0040% |
| hat (large) | 994 | 90 | 0.337 | 0.156 | 0.286 | 38.1% | 0.0025% |

| Condition | θ=0.231 | θ=0.293 | θ=0.359 | θ=0.409 | θ=0.5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| clean | 0.7% | 1.1% | 1.9% | 4.6% | 13.7% |
| sunglasses (normal) | 23.1% | 40.2% | 61.4% | 77.9% | 96.1% |
| sunglasses (large) | 72.1% | 86.3% | 95.7% | 98.7% | 100.0% |
| mask (normal) | 6.8% | 10.6% | 18.3% | 27.9% | 56.1% |
| mask (large) | 24.7% | 33.6% | 50.2% | 63.7% | 85.8% |
| hat (normal) | 7.0% | 15.8% | 30.2% | 46.2% | 77.9% |
| hat (large) | 24.2% | 38.1% | 59.0% | 75.8% | 95.1% |

## Experiments 5 to 7. YouTube Faces

| Item | Value |
| --- | --- |
| People | 400 chosen with seed 0 from the 984 with at least two usable videos (YTF errata removed) |
| Videos | per person, video A for enrollment and video B for queries |
| Frames | the middle 64 frames of each video: 49,191 frames, 98.2% with exactly one detected face |
| Template E1 | the most frontal detected frame of video A |
| Template E2 | the person's first LFW photo (347 of the 400 people) |
| Split | people halved into dev and test; thresholds at a fixed FMR are set on dev and applied to test |
| Burst | 16 frames of video B. Stride 1: four windows of 16 consecutive frames. Stride 4: one window of 16 frames over 64 |
| Head pose | YTF `headpose_DB`; row and column order established against a landmark-based yaw estimate (correlation 0.85) |

### Experiment 5. Pose and session, single frame

Same session = other frames of video A; different session = frames of video B.

| template | session | abs yaw (deg) | frames | people | genuine mean | genuine 5% | FNMR 0.293 | FNMR 0.359 | FMR 0.293 | FMR 0.359 |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| E1 | same | 0-15 | 12087 | 354 | 0.801 | 0.551 | 4.1e-04 (5/12087) | 0.29% (35/12087) | 6.6e-05 (318/4798539) | 1.0e-06 (5/4798539) |
| E1 | same | 15-30 | 5780 | 341 | 0.785 | 0.533 | 6.9e-04 (4/5780) | 0.36% (21/5780) | 7.3e-05 (167/2294660) | 3.1e-06 (7/2294660) |
| E1 | same | 30-45 | 3607 | 290 | 0.768 | 0.528 | 5.5e-04 (2/3607) | 0.17% (6/3607) | 4.7e-05 (67/1431979) | 7.0e-07 (1/1431979) |
| E1 | same | 45+ | 2070 | 137 | 0.713 | 0.391 | 2.71% (56/2070) | 4.64% (96/2070) | 6.4e-05 (53/821790) | 0/821790 (<= 3.7e-06) |
| E1 | same | all | 23916 | 397 | 0.783 | 0.523 | 0.29% (70/23916) | 0.69% (166/23916) | 6.5e-05 (617/9494652) | 1.4e-06 (13/9494652) |
| E1 | different | 0-15 | 10762 | 342 | 0.420 | 0.148 | 21.81% (2347/10762) | 35.36% (3805/10762) | 3.6e-05 (153/4272514) | 1.6e-06 (7/4272514) |
| E1 | different | 15-30 | 6277 | 342 | 0.426 | 0.147 | 20.36% (1278/6277) | 33.07% (2076/6277) | 5.9e-05 (148/2491969) | 0/2491969 (<= 1.2e-06) |
| E1 | different | 30-45 | 3765 | 296 | 0.415 | 0.175 | 21.09% (794/3765) | 32.99% (1242/3765) | 5.8e-05 (86/1494705) | 3.3e-06 (5/1494705) |
| E1 | different | 45+ | 2781 | 145 | 0.370 | 0.128 | 31.64% (880/2781) | 47.14% (1311/2781) | 1.0e-05 (11/1104057) | 0/1104057 (<= 2.7e-06) |
| E1 | different | all | 23858 | 396 | 0.413 | 0.143 | 22.90% (5463/23858) | 36.17% (8630/23858) | 4.2e-05 (400/9471626) | 1.3e-06 (12/9471626) |
| E2 | same | 0-15 | 11049 | 315 | 0.398 | 0.056 | 23.03% (2545/11049) | 33.46% (3697/11049) | 4.9e-05 (189/3834003) | 5.2e-07 (2/3834003) |
| E2 | same | 15-30 | 4965 | 298 | 0.423 | 0.051 | 17.91% (889/4965) | 26.71% (1326/4965) | 3.8e-05 (66/1722855) | 5.8e-07 (1/1722855) |
| E2 | same | 30-45 | 3046 | 248 | 0.405 | 0.051 | 19.50% (594/3046) | 29.68% (904/3046) | 2.2e-05 (23/1056962) | 0/1056962 (<= 2.8e-06) |
| E2 | same | 45+ | 1729 | 112 | 0.405 | 0.209 | 18.91% (327/1729) | 32.39% (560/1729) | 5.0e-06 (3/599963) | 0/599963 (<= 5.0e-06) |
| E2 | same | all | 21128 | 347 | 0.403 | 0.060 | 21.63% (4571/21128) | 31.84% (6728/21128) | 3.8e-05 (281/7331416) | 4.1e-07 (3/7331416) |
| E2 | different | 0-15 | 9304 | 298 | 0.383 | 0.004 | 23.04% (2144/9304) | 37.24% (3465/9304) | 1.6e-05 (52/3228488) | 3.1e-07 (1/3228488) |
| E2 | different | 15-30 | 5693 | 302 | 0.427 | 0.094 | 15.51% (883/5693) | 26.12% (1487/5693) | 2.5e-05 (49/1975471) | 2.0e-06 (4/1975471) |
| E2 | different | 30-45 | 3209 | 256 | 0.404 | 0.042 | 22.50% (722/3209) | 33.53% (1076/3209) | 1.4e-05 (16/1113523) | 0/1113523 (<= 2.7e-06) |
| E2 | different | 45+ | 2513 | 124 | 0.369 | 0.040 | 21.89% (550/2513) | 40.31% (1013/2513) | 1.9e-05 (17/872011) | 0/872011 (<= 3.4e-06) |
| E2 | different | all | 20921 | 346 | 0.395 | 0.022 | 21.22% (4439/20921) | 34.40% (7197/20921) | 1.9e-05 (136/7259587) | 6.9e-07 (5/7259587) |

![genuine score against yaw](exp5_ytf_pose/figures/yaw_vs_genuine.png)

### Experiment 6. Single frame against a burst

Single = first frame of the burst; k1 = 1-of-16.

| template | stride | method | bursts (test) | theta (FMR 1e-3) | test FNMR | theta (FMR 1e-4) | test FNMR | at theta 0.293: FMR | FNMR |
| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| E1 | 1 | single | 757 | 0.225 | 11.36% (86/757) | 0.276 | 18.89% (143/757) | 0/150643 (<= 2.0e-05) | 22.06% (167/757) |
| E1 | 1 | mean embedding | 757 | 0.229 | 8.85% (67/757) | 0.277 | 14.80% (112/757) | 0/150643 (<= 2.0e-05) | 17.70% (134/757) |
| E1 | 1 | mean score | 757 | 0.216 | 9.64% (73/757) | 0.259 | 15.72% (119/757) | 0/150643 (<= 2.0e-05) | 21.40% (162/757) |
| E1 | 1 | k1 | 757 | 0.258 | 8.32% (63/757) | 0.299 | 14.80% (112/757) | 1.1e-04 (16/150643) | 13.74% (104/757) |
| E1 | 4 | single | 198 | 0.229 | 13.13% (26/198) | 0.273 | 20.71% (41/198) | 0/39402 (<= 7.6e-05) | 24.75% (49/198) |
| E1 | 4 | mean embedding | 198 | 0.231 | 7.07% (14/198) | 0.294 | 15.15% (30/198) | 2.5e-05 (1/39402) | 15.15% (30/198) |
| E1 | 4 | mean score | 198 | 0.208 | 8.08% (16/198) | 0.252 | 14.14% (28/198) | 0/39402 (<= 7.6e-05) | 20.71% (41/198) |
| E1 | 4 | k1 | 198 | 0.262 | 7.58% (15/198) | 0.316 | 14.14% (28/198) | 1.5e-04 (6/39402) | 11.11% (22/198) |
| E2 | 1 | single | 666 | 0.218 | 10.36% (69/666) | 0.263 | 12.46% (83/666) | 8.6e-06 (1/115884) | 16.22% (108/666) |
| E2 | 1 | mean embedding | 666 | 0.217 | 8.86% (59/666) | 0.263 | 10.36% (69/666) | 2.6e-05 (3/115884) | 12.01% (80/666) |
| E2 | 1 | mean score | 666 | 0.203 | 9.01% (60/666) | 0.250 | 10.81% (72/666) | 0/115884 (<= 2.6e-05) | 15.17% (101/666) |
| E2 | 1 | k1 | 666 | 0.248 | 8.56% (57/666) | 0.289 | 10.21% (68/666) | 1.4e-04 (16/115884) | 10.36% (69/666) |
| E2 | 4 | single | 174 | 0.223 | 11.49% (20/174) | 0.269 | 13.22% (23/174) | 0/30276 (<= 9.9e-05) | 18.39% (32/174) |
| E2 | 4 | mean embedding | 174 | 0.219 | 8.05% (14/174) | 0.278 | 9.20% (16/174) | 0/30276 (<= 9.9e-05) | 10.34% (18/174) |
| E2 | 4 | mean score | 174 | 0.195 | 8.05% (14/174) | 0.254 | 10.92% (19/174) | 0/30276 (<= 9.9e-05) | 14.37% (25/174) |
| E2 | 4 | k1 | 174 | 0.254 | 8.62% (15/174) | 0.299 | 9.77% (17/174) | 2.0e-04 (6/30276) | 9.77% (17/174) |

Relative FNMR reduction against the single frame:

| template | stride | method | at FMR 1e-3 | at FMR 1e-4 |
| --- | ---: | --- | ---: | ---: |
| E1 | 1 | mean embedding | 22% | 22% |
| E1 | 1 | mean score | 15% | 17% |
| E1 | 1 | k1 | 27% | 22% |
| E1 | 4 | mean embedding | 46% | 27% |
| E1 | 4 | mean score | 38% | 32% |
| E1 | 4 | k1 | 42% | 32% |
| E2 | 1 | mean embedding | 14% | 17% |
| E2 | 1 | mean score | 13% | 13% |
| E2 | 1 | k1 | 17% | 18% |
| E2 | 4 | mean embedding | 30% | 30% |
| E2 | 4 | mean score | 30% | 17% |
| E2 | 4 | k1 | 25% | 26% |

| stride | mean pairwise cosine between frames | 5% | 95% |
| ---: | ---: | ---: | ---: |
| 1 | 0.866 | 0.720 | 0.958 |
| 4 | 0.776 | 0.591 | 0.919 |

### Experiment 7. Rules for combining the 16 frames

E1 template, stride 1. Gate columns: 100 test people enrolled, at the FMR 10⁻³ threshold. Extra depth is per person in a 1-bit circuit, on top of 1 + 4k.

| rule | theta (FMR 1e-3) | test FNMR | theta (FMR 1e-4) | test FNMR | at theta 0.293: FMR | FNMR | gate FNIR | gate FPIR | extra depth | scores shown to gate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| single | 0.225 | 11.36% (86/757) | 0.276 | 18.89% (143/757) | 0/150643 (<= 2.0e-05) | 22.06% (167/757) | 15.30% (58/379) | 14.02% (53/378) | +0 | n |
| max | 0.258 | 8.32% (63/757) | 0.299 | 14.80% (112/757) | 1.1e-04 (16/150643) | 13.74% (104/757) | 12.14% (46/379) | 11.90% (45/378) | +4 | 16n |
| min | 0.184 | 10.57% (80/757) | 0.223 | 17.70% (134/757) | 0/150643 (<= 2.0e-05) | 32.36% (245/757) | 14.78% (56/379) | 9.79% (37/378) | +4 | 16n |
| majority | 0.215 | 9.38% (71/757) | 0.261 | 16.64% (126/757) | 0/150643 (<= 2.0e-05) | 22.19% (168/757) | 13.46% (51/379) | 12.70% (48/378) | +24 | 16n |
| mean score | 0.216 | 9.64% (73/757) | 0.259 | 15.72% (119/757) | 0/150643 (<= 2.0e-05) | 21.40% (162/757) | 13.72% (52/379) | 12.96% (49/378) | +0 | 16n |
| mean embedding | 0.229 | 8.85% (67/757) | 0.277 | 14.80% (112/757) | 0/150643 (<= 2.0e-05) | 17.70% (134/757) | 12.66% (48/379) | 13.76% (52/378) | +0 | n |
| k1 | 0.258 | 8.32% (63/757) | 0.299 | 14.80% (112/757) | 1.1e-04 (16/150643) | 13.74% (104/757) | 12.14% (46/379) | 11.90% (45/378) | +4 | 16n |
| k2 | 0.247 | 8.45% (64/757) | 0.290 | 14.80% (112/757) | 6.0e-05 (9/150643) | 15.59% (118/757) | 12.40% (47/379) | 13.23% (50/378) | +24 | 16n |
| k3 | 0.239 | 8.59% (65/757) | 0.283 | 14.66% (111/757) | 2.7e-05 (4/150643) | 17.17% (130/757) | 12.40% (47/379) | 14.29% (54/378) | +24 | 16n |
| k4 | 0.234 | 8.72% (66/757) | 0.277 | 15.06% (114/757) | 1.3e-05 (2/150643) | 17.97% (136/757) | 12.93% (49/379) | 13.76% (52/378) | +24 | 16n |
| k5 | 0.229 | 8.98% (68/757) | 0.274 | 15.32% (116/757) | 6.6e-06 (1/150643) | 18.49% (140/757) | 12.93% (49/379) | 12.70% (48/378) | +24 | 16n |
| k6 | 0.225 | 8.98% (68/757) | 0.268 | 15.06% (114/757) | 6.6e-06 (1/150643) | 19.82% (150/757) | 13.19% (50/379) | 14.02% (53/378) | +24 | 16n |
| k7 | 0.221 | 9.51% (72/757) | 0.267 | 15.72% (119/757) | 0/150643 (<= 2.0e-05) | 20.74% (157/757) | 13.46% (51/379) | 13.23% (50/378) | +24 | 16n |
| k8 | 0.217 | 9.25% (70/757) | 0.263 | 16.12% (122/757) | 0/150643 (<= 2.0e-05) | 22.19% (168/757) | 13.19% (50/379) | 13.49% (51/378) | +24 | 16n |
| k9 | 0.214 | 9.78% (74/757) | 0.261 | 16.91% (128/757) | 0/150643 (<= 2.0e-05) | 22.85% (173/757) | 13.98% (53/379) | 13.49% (51/378) | +24 | 16n |
| k10 | 0.210 | 11.23% (85/757) | 0.253 | 17.57% (133/757) | 0/150643 (<= 2.0e-05) | 24.97% (189/757) | 15.83% (60/379) | 13.76% (52/378) | +24 | 16n |
| k11 | 0.207 | 11.76% (89/757) | 0.252 | 19.02% (144/757) | 0/150643 (<= 2.0e-05) | 27.08% (205/757) | 16.89% (64/379) | 13.76% (52/378) | +24 | 16n |
| k12 | 0.204 | 12.42% (94/757) | 0.247 | 18.89% (143/757) | 0/150643 (<= 2.0e-05) | 28.93% (219/757) | 17.94% (68/379) | 13.76% (52/378) | +24 | 16n |
| k13 | 0.200 | 13.08% (99/757) | 0.240 | 19.02% (144/757) | 0/150643 (<= 2.0e-05) | 30.12% (228/757) | 18.73% (71/379) | 12.96% (49/378) | +24 | 16n |
| k14 | 0.195 | 13.87% (105/757) | 0.236 | 20.08% (152/757) | 0/150643 (<= 2.0e-05) | 31.04% (235/757) | 19.53% (74/379) | 12.70% (48/378) | +24 | 16n |
| k15 | 0.189 | 14.40% (109/757) | 0.230 | 20.74% (157/757) | 0/150643 (<= 2.0e-05) | 33.16% (251/757) | 20.58% (78/379) | 11.11% (42/378) | +24 | 16n |
| k16 | 0.182 | 16.51% (125/757) | 0.223 | 22.85% (173/757) | 0/150643 (<= 2.0e-05) | 36.59% (277/757) | 22.96% (87/379) | 9.79% (37/378) | +4 | 16n |

![k sweep](exp7_ytf_rules/figures/k_sweep.png)
