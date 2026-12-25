# Experiment 3: detecting the 1-bit attack by queries near the threshold

## Depth of the detector

| Method | Extra depth | Why |
| --- | --- | --- |
| A: square then compare | 1 + 4k′ (f3 EvalPoly drops 4 levels, experiment 1) | band gap ~2*gamma*delta′/c is small, so k′ is large (e.g. 9–11); needs a separate OR, overall deeper |
| B: difference of two step functions (recommended) | 0 | z_i = step(s-(theta-gamma)) - step(s-(theta+gamma)); each step shares the main comparison depth 1+4k, counting and epoch accumulation are additions (depth 0), so the total equals the main circuit |

Method B is recommended: it reuses the main comparison at two shifted thresholds, so the detector runs alongside the membership circuit with no added multiplicative depth; the cost is three per-person comparisons (theta-gamma, theta, theta+gamma) instead of one.

## How often queries land near theta

A query is counted as near-boundary when its best gallery score is within gamma of theta=0.293 (gate of 192 people). r0 is measured on 384 normal queries (cached CKKS scores); r_att on 226800 boundary-search queries from experiment 2.

| gamma | r0 (normal) | r_att (attack) |
| ---: | ---: | ---: |
| 0.02 | 0.0182 | 0.880 |
| 0.05 | 0.0495 | 0.915 |
| 0.1 | 0.2656 | 0.944 |

## Queries until the detector fires

With Q_e normal queries per epoch, the near-boundary counter has mean r0*Q_e and standard deviation sqrt(r0*Q_e); an attacker adding r_att per query is caught after about 3*sqrt(r0*Q_e)/r_att queries. Compare with the 11,340 queries used to reconstruct a template (experiment 2).

| epoch | gamma | detect-after (queries) |
| --- | ---: | ---: |
| 7 days (Q_e=5376) | 0.02 | 34 |
| 7 days (Q_e=5376) | 0.05 | 53 |
| 7 days (Q_e=5376) | 0.1 | 120 |
| 30 days (Q_e=23040) | 0.02 | 70 |
| 30 days (Q_e=23040) | 0.05 | 111 |
| 30 days (Q_e=23040) | 0.1 | 249 |

If detection-after is well under 11,340 (540 boundary points x 21 queries), the near-boundary counter catches the reconstruction attack before it finishes. The first-pass (impersonation) cost is 1/FPIR(n) and is bounded by theta, not by this counter.

## Limitation

- A slow attack spread across many epochs evades a counter that resets each epoch; this must be paired with per-epoch secret rotation of the templates (report Goal 4).
- Here a query is scored near-boundary by its best score; the per-person count form gives similar conclusions.
