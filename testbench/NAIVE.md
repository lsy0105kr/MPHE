# Naive evaluation · lfw

- Date: 2026-12-11 19:35
- 50 people enrolled across 3 companies; each is queried once with a second photo (50 genuine pairs, 2450 impostor pairs)
- Face model buffalo_sc, θ = 0.5
- Latency is the median CKKS core time of one query against the whole gallery (single process, sequential, OMP_NUM_THREADS=2, no network, no face extraction)

| Layout | Query | Latency ms | Result ciphertexts | FNMR | FMR | Max CKKS error | Decisions changed |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| (no encryption) | — | 0.0414 | — | 6.00% | 0.0000% | — | — |
| none | encrypted | 5323 | 50 | 6.00% | 0.0000% | 1.06e-11 | 0 |
| none | in the clear | 4883 | 50 | 6.00% | 0.0000% | 8.24e-12 | 0 |
| horizontal | encrypted | 696 | 5 | 6.00% | 0.0000% | 2.85e-11 | 0 |
| horizontal | in the clear | 642 | 5 | 6.00% | 0.0000% | 2.07e-11 | 0 |
| vertical | encrypted | not supported | | | | | |
| vertical | in the clear | 1291 | 1 | 6.00% | 0.0000% | 3.27e-11 | 0 |
| diagonal | encrypted | 7910 | 1 | 6.00% | 0.0000% | 3.10e-11 | 0 |
| diagonal | in the clear | 2812 | 1 | 6.00% | 0.0000% | 2.32e-11 | 0 |

FNMR: same person scores below θ. FMR: different person scores at or above θ. Every rate in an encrypted row is computed from scores produced by that configuration. "Decisions changed" counts pairs whose score falls on the other side of θ than the unencrypted score. The vertical layout has no encrypted-query circuit. The diagonal layout is the HyDia packing (PoPETs 2025): 512 diagonal ciphertexts, the query rotated 511 times, one score per slot; this implementation rotates by one slot repeatedly with a single joint rotation key.
