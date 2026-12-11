# Naive evaluation · lfw

- Date: 2026-12-11 18:58
- 50 people enrolled across 3 companies; each is queried once with a second photo (50 genuine pairs, 2450 impostor pairs)
- Face model buffalo_sc, θ = 0.5
- Latency is the median CKKS core time of one query against the whole gallery (single process, sequential, OMP_NUM_THREADS=2, no network, no face extraction)

| Layout | Query | Latency ms | Result ciphertexts | FNMR | FMR | Max CKKS error | Decisions changed |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| (no encryption) | — | 0.0274 | — | 6.00% | 0.0000% | — | — |
| none | encrypted | 6341 | 50 | 6.00% | 0.0000% | 1.02e-11 | 0 |
| none | in the clear | 5858 | 50 | 6.00% | 0.0000% | 7.98e-12 | 0 |
| horizontal | encrypted | 1051 | 5 | 6.00% | 0.0000% | 3.31e-11 | 0 |
| horizontal | in the clear | 976 | 5 | 6.00% | 0.0000% | 3.26e-11 | 0 |
| vertical | encrypted | not supported | | | | | |
| vertical | in the clear | 1526 | 1 | 6.00% | 0.0000% | 2.35e-11 | 0 |

FNMR: same person scores below θ. FMR: different person scores at or above θ. Every rate in an encrypted row is computed from scores produced by that configuration. "Decisions changed" counts pairs whose score falls on the other side of θ than the unencrypted score. The vertical layout has no encrypted-query circuit.
