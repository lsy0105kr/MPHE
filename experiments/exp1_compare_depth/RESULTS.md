# Experiment 1: cost of a 1-bit membership output against score disclosure

Machine: WSL2 (12 GB), Intel Core Ultra 7 155H, OMP_NUM_THREADS=2, idle. Peak memory from /usr/bin/time -v.

Fixed: theta = 0.293 (FMR = 0.01% on the dev half), scaling modulus 2^50, 128-bit security, 2 threads (as in the testbench). Independent variables: the output (the n scores, or one membership bit) and the number of enrolled people n.

- Score disclosure: inner product under encryption, the n scores are decrypted and compared with theta in plaintext. Its decisions equal the unencrypted ones (testbench: max score error 5.7e-11, no decision differs).
- 1 bit: b_i = (1 + f3^k((s_i - theta)/2))/2 per person, then OR as 1 - prod(1 - b_i), all under encryption. f3(x) = (35x - 35x^3 + 21x^5 - 5x^7)/16.

## Table 1. Choosing k

Equal accuracy means: the 1-bit decision equals the score-disclosure decision (max_i s_i >= theta) on every gate query (the n enrolled people and up to n outsiders; LFW, cached CKKS scores of the testbench), so FNIR and FPIR are equal too. For each n, k is the smallest number of f3 iterations that reaches it. The 1-bit arithmetic is evaluated in plaintext in this table. People come from the test half first, then the dev half.

| n | outsider queries | FNIR | FPIR | decisions differing from score disclosure at k = 3 / 4 / 5 / 6 / 7 / 8 | chosen k |
| ---: | ---: | ---: | ---: | --- | ---: |
| 192 | 192 | 1.04% | 0.00% | 194 / 22 / 0 / 0 / 0 / 0 | 5 |
| 384 | 384 | 0.78% | 2.08% | 379 / 180 / 1 / 0 / 0 / 0 | 6 |
| 768 | 316 | 0.91% | 5.06% | 307 / 301 / 5 / 0 / 0 / 0 | 6 |

FNIR and FPIR are those of score disclosure, and of the 1-bit output at the chosen k.

## Table 2. Cost at equal accuracy

Each circuit: keys generated once, then 20 real gate queries (10 enrolled, 10 outsiders; in each group the 5 whose best score is closest to theta and 5 random ones). Query time is the median (min to max).

Level = levels the circuit consumed, read from the ciphertext after the inner product / comparison / OR; the parameter depth is set to exactly that. logQ and the ring dimension N follow from the level count, the scaling modulus and the security level. Key size, times and memory are measured.

| n | output | k | level after ip / cmp / OR | logQ | N | eval keys MB | key gen s | query s | peak MB |
| ---: | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 192 | scores | — | 1 / 1 / 1 | 130 | 16384 | 3 | 0.01 | 0.009 (0.008 to 0.010) | 21 |
| 192 | 1 bit | 5 | 1 / 21 / 29 | 1530 | 131072 | 2214 | 5.26 | 14.458 (12.883 to 16.555) | 3399 |
| 384 | scores | — | 1 / 1 / 1 | 130 | 16384 | 3 | 0.03 | 0.012 (0.009 to 0.020) | 20 |
| 384 | 1 bit | 6 | 1 / 25 / 34 | 1780 | 131072 | 2820 | 9.03 | 20.601 (19.653 to 22.858) | 4209 |
| 768 | scores | — | 1 / 1 / 1 | 130 | 16384 | 3 | 0.03 | 0.012 (0.010 to 0.017) | 21 |
| 768 | 1 bit | 6 | 1 / 25 / 35 | 1830 | 131072 | 3234 | 8.76 | 21.808 (19.262 to 22.852) | 4668 |

## Ciphertext decisions of the table 2 runs

| n | k | queries | same decision as score disclosure | closest best score to theta | largest difference between ciphertext output and plaintext arithmetic |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 192 | 5 | 20 | 20 | 0.0034 | 5.8e-06 |
| 384 | 6 | 20 | 20 | 0.0007 | 1.2e-05 |
| 768 | 6 | 20 | 20 | 0.0003 | 1.1e-05 |

## Notes

- All rows of table 2 use the same single-key binary. The inner product is simulated by one plaintext multiply and rescale (1 level), so the times are those of the comparison and OR, not of a full query.
- Each degree-7 f3 EvalPoly consumes 4 levels in OpenFHE 1.6.1 (3 in theory).
- theta is fixed, so FPIR grows with n. From n = 384 the gate includes people of the dev half, on which theta was chosen.
- Each run is capped at 10 GB of address space.
