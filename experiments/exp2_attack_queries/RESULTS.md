# Experiment 2: template reconstruction from disclosed scores and from a 1-bit answer

## Part 2a — score disclosure (real cipher path)

Querying e_1..e_512 against 192 enrolled people reconstructs every template (slot i of the score for e_j is x_i[j]).

- Max absolute error vs the true template: 4.49e-11
- Min / mean cosine of reconstructed vs true: 1.0000 / 1.0000
- Time for 512 queries: 620.1 s

With plaintext scores revealed, reconstruction is exact to CKKS precision.

## Part 2b — 1-bit oracle attack (plaintext simulation)

O(q) = [max_i <q, x_i> >= theta]. Stage 1 finds a passing point; stage 2 binary-searches the boundary in 540 directions (P=20 steps each) and solves for the template.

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

Stage 1 (first pass) falls with n; stage 2 is flat; the total stays near P*(d+1) ~ 10k and varies little across n. Censored rows (no passing candidate within the LFW pool) are marked by passing=0.

## Limitations

- Stage 2 is a plaintext simulation of the 1-bit oracle; a sample is revalidated on the cipher path.
- The candidate pool is the ~12k other LFW images, so small-n stage-1 counts can be censored.
