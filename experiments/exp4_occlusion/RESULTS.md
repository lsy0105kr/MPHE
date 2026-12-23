# Experiment 4 — synthetic occlusion on LFW

- 1084 LFW people with two photos. Template = first photo, query = second photo.
- Occlusion (sunglasses / mask / hat) placed from landmarks, re-run through detect+align+recognize.
- Baseline = clean second photo. Decisions on plaintext scores; a cipher sample revalidates them.

## Genuine score and gate error by occlusion

| Condition | Detected | FTA | Genuine mean | Genuine p5 | Drop vs clean | FNMR@0.293 (+FTA) | FMR@0.293 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| clean (baseline) | 1084 | 0 | 0.620 | 0.416 | — | 1.1% | 0.0070% |
| sunglasses (normal) | 1034 | 50 | 0.327 | 0.150 | 0.296 | 40.2% | 0.0020% |
| sunglasses (large) | 741 | 343 | 0.211 | 0.059 | 0.420 | 86.3% | 0.0010% |
| mask (normal) | 1044 | 40 | 0.480 | 0.271 | 0.142 | 10.6% | 0.0044% |
| mask (large) | 909 | 175 | 0.386 | 0.178 | 0.236 | 33.6% | 0.0039% |
| hat (normal) | 1066 | 18 | 0.416 | 0.228 | 0.205 | 15.8% | 0.0040% |
| hat (large) | 994 | 90 | 0.337 | 0.156 | 0.286 | 38.1% | 0.0025% |

FNMR counts a detection failure (FTA) as a rejection, since an undetected face does not pass the gate. FMR uses the detected occluded queries against other people. Genuine n equals the detected count.

## FNMR across thresholds (detection-failure included)

| Condition | θ=0.231 | θ=0.293 | θ=0.359 | θ=0.409 | θ=0.5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| clean | 0.7% | 1.1% | 1.9% | 4.6% | 13.7% |
| sunglasses (normal) | 23.1% | 40.2% | 61.4% | 77.9% | 96.1% |
| sunglasses (large) | 72.1% | 86.3% | 95.7% | 98.7% | 100.0% |
| mask (normal) | 6.8% | 10.6% | 18.3% | 27.9% | 56.1% |
| mask (large) | 24.7% | 33.6% | 50.2% | 63.7% | 85.8% |
| hat (normal) | 7.0% | 15.8% | 30.2% | 46.2% | 77.9% |
| hat (large) | 24.2% | 38.1% | 59.0% | 75.8% | 95.1% |

## KoIn footnote (synthetic vs real mask, 2 identities)

| Person | Synthetic mask score | Real mask score (mean) | Real n |
| --- | ---: | ---: | ---: |
| 0055 | 0.40742892270268327 | 0.42328523348222136 | 11 |

Two identities only; this is an illustration, not a statistic.

Cipher recheck (186 masked queries, vertical layout): max error 3.61e-11, decision mismatches 0.

## Limitations

- Synthetic solid-shape occlusion ("structure-aware block", as in OCFR-2022), not a photorealistic render such as MaskTheFace; it does not reproduce texture, shadow or fit variation.
- LFW is skewed toward Western faces.
- Occlusion is applied to the query only; the template is a clean frontal photo.
