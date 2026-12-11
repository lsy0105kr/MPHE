# Testbench results · lfw

- Date: 2026-12-12 01:48
- Dataset: lfw, 1084 people with two usable photos (first enrolled, second queried). Face model buffalo_sc
- 3 companies holding key shares. Single process, sequential, OMP_NUM_THREADS=2, no network, no face extraction time
- Largest CKKS error in table 1: 4.50e-11. Decisions that differ from the unencrypted computation: 0

## Table 1. Packing layout × query × gallery size

Each cell is measured on up to 20 queries: enrolled people's second photos and people outside the gallery, half each. The encrypted and the plaintext query run back to back for every query. One ciphertext holds 16 people, so the horizontal layout steps up at 17 people per company.

### Query latency (median ms)

| Layout | Query | 1/company | 8/company | 16/company | 17/company | 32/company | 64/company |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| none | encrypted | 226 | 1777 | 3525 | 4120 | 8270 | 21108 |
| none | plaintext | 198 | 1591 | 3180 | 3738 | 7884 | 18794 |
| horizontal | encrypted | 448 | 449 | 444 | 882 | 927 | 1413 |
| horizontal | plaintext | 417 | 411 | 402 | 806 | 847 | 1251 |
| vertical | encrypted | 6988 | 7594 | 7696 | 6766 | 8571 | 7594 |
| vertical | plaintext | 1139 | 1203 | 1113 | 1023 | 1323 | 1214 |
| diagonal | encrypted | 7146 | 6449 | 6955 | 5609 | 5760 | 6203 |
| diagonal | plaintext | 2443 | 2249 | 2275 | 1952 | 1905 | 2096 |

### All measurements

| Layout | Query | People per company | People | Latency ms (min–max) | Result ciphertexts | Enrollment change ms | Max CKKS error |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| none | encrypted | 1 | 3 | 226 (205–250) | 3 | 5.6 | 1.45e-11 |
| none | encrypted | 8 | 24 | 1777 (1649–2249) | 24 | 6.6 | 1.07e-11 |
| none | encrypted | 16 | 48 | 3525 (3390–3835) | 48 | 6.5 | 8.61e-12 |
| none | encrypted | 17 | 51 | 4120 (3626–5231) | 51 | 11.7 | 1.13e-11 |
| none | encrypted | 32 | 96 | 8270 (6859–9562) | 96 | 6.9 | 1.34e-11 |
| none | encrypted | 64 | 192 | 21108 (16949–25643) | 192 | 11.7 | 1.91e-11 |
| none | plaintext | 1 | 3 | 198 (176–219) | 3 | 5.6 | 3.38e-12 |
| none | plaintext | 8 | 24 | 1591 (1520–1936) | 24 | 6.6 | 6.21e-12 |
| none | plaintext | 16 | 48 | 3180 (3053–3532) | 48 | 6.5 | 7.72e-12 |
| none | plaintext | 17 | 51 | 3738 (3287–5083) | 51 | 11.7 | 7.41e-12 |
| none | plaintext | 32 | 96 | 7884 (6399–11313) | 96 | 6.9 | 8.84e-12 |
| none | plaintext | 64 | 192 | 18794 (15065–27010) | 192 | 11.7 | 8.44e-12 |
| horizontal | encrypted | 1 | 3 | 448 (419–485) | 3 | 15.8 | 2.03e-11 |
| horizontal | encrypted | 8 | 24 | 449 (434–494) | 3 | 14.6 | 2.35e-11 |
| horizontal | encrypted | 16 | 48 | 444 (426–489) | 3 | 30.2 | 3.00e-11 |
| horizontal | encrypted | 17 | 51 | 882 (840–930) | 6 | 30.8 | 3.19e-11 |
| horizontal | encrypted | 32 | 96 | 927 (859–997) | 6 | 48.4 | 3.22e-11 |
| horizontal | encrypted | 64 | 192 | 1413 (1022–1855) | 12 | 42.2 | 2.61e-11 |
| horizontal | plaintext | 1 | 3 | 417 (370–449) | 3 | 15.8 | 2.16e-11 |
| horizontal | plaintext | 8 | 24 | 411 (380–438) | 3 | 14.6 | 1.86e-11 |
| horizontal | plaintext | 16 | 48 | 402 (386–431) | 3 | 30.2 | 2.51e-11 |
| horizontal | plaintext | 17 | 51 | 806 (761–860) | 6 | 30.8 | 2.56e-11 |
| horizontal | plaintext | 32 | 96 | 847 (786–1010) | 6 | 48.4 | 2.42e-11 |
| horizontal | plaintext | 64 | 192 | 1251 (966–1695) | 12 | 42.2 | 2.24e-11 |
| vertical | encrypted | 1 | 3 | 6988 (6025–8872) | 1 | 14615 | 1.72e-11 |
| vertical | encrypted | 8 | 24 | 7594 (6312–9604) | 1 | 14030 | 2.86e-11 |
| vertical | encrypted | 16 | 48 | 7696 (6552–10321) | 1 | 14054 | 2.50e-11 |
| vertical | encrypted | 17 | 51 | 6766 (6714–7608) | 1 | 14741 | 2.75e-11 |
| vertical | encrypted | 32 | 96 | 8571 (6582–10449) | 1 | 17988 | 4.19e-11 |
| vertical | encrypted | 64 | 192 | 7594 (7033–8489) | 1 | 16726 | 4.50e-11 |
| vertical | plaintext | 1 | 3 | 1139 (905–1581) | 1 | 14615 | 9.87e-12 |
| vertical | plaintext | 8 | 24 | 1203 (897–1587) | 1 | 14030 | 2.25e-11 |
| vertical | plaintext | 16 | 48 | 1113 (952–1940) | 1 | 14054 | 2.53e-11 |
| vertical | plaintext | 17 | 51 | 1023 (981–1109) | 1 | 14741 | 2.15e-11 |
| vertical | plaintext | 32 | 96 | 1323 (971–2346) | 1 | 17988 | 2.17e-11 |
| vertical | plaintext | 64 | 192 | 1214 (1004–1683) | 1 | 16726 | 2.62e-11 |
| diagonal | encrypted | 1 | 3 | 7146 (6844–7830) | 1 | 14999 | 2.90e-11 |
| diagonal | encrypted | 8 | 24 | 6449 (5711–9611) | 1 | 15596 | 2.39e-11 |
| diagonal | encrypted | 16 | 48 | 6955 (5540–10014) | 1 | 15279 | 3.23e-11 |
| diagonal | encrypted | 17 | 51 | 5609 (5138–7180) | 1 | 12525 | 3.72e-11 |
| diagonal | encrypted | 32 | 96 | 5760 (5016–7670) | 1 | 12683 | 3.79e-11 |
| diagonal | encrypted | 64 | 192 | 6203 (4878–6683) | 1 | 12779 | 3.21e-11 |
| diagonal | plaintext | 1 | 3 | 2443 (2332–2604) | 1 | 14999 | 2.18e-11 |
| diagonal | plaintext | 8 | 24 | 2249 (2036–2747) | 1 | 15596 | 1.87e-11 |
| diagonal | plaintext | 16 | 48 | 2275 (1875–3195) | 1 | 15279 | 2.41e-11 |
| diagonal | plaintext | 17 | 51 | 1952 (1743–2476) | 1 | 12525 | 2.47e-11 |
| diagonal | plaintext | 32 | 96 | 1905 (1763–2853) | 1 | 12683 | 3.13e-11 |
| diagonal | plaintext | 64 | 192 | 2096 (1744–2272) | 1 | 12779 | 2.54e-11 |

Latency is the CKKS core time of one query against the whole gallery: query encode/encrypt, encrypted matching, partial decryption by every company, Fusion and the decision. Enrollment change is the encryption time caused by adding one employee to company A. The horizontal layout re-encrypts only the block that changed; the vertical and diagonal layouts re-encrypt all 512 ciphertexts of every company. The vertical layout with an encrypted query needs 512 query ciphertexts, one per coordinate.

## Table 2. Threshold rules

All scores are computed by the encrypted pipeline. People are split in two halves: θ is chosen on the dev half (542 people, 293222 impostor pairs) and applied to the test half (542 people). FMR and FNMR use every test pair (542 genuine, 293222 impostor). FNIR and FPIR use a gate with 192 enrolled test people, queried by those 192 people and by 192 other test people.

| Rule | θ | FMR | FNMR | FNIR | FPIR |
| --- | ---: | ---: | ---: | ---: | ---: |
| Demo default | 0.500 | 0.0000% (0 / 293222) | 11.44% (62 / 542) | 10.42% (20 / 192) | 0.00% (0 / 192) |
| Equal error rate on dev (FNMR = FMR) | 0.172 | 0.9061% (2657 / 293222) | 0.18% (1 / 542) | 0.00% (0 / 192) | 80.21% (154 / 192) |
| FMR = 1% on dev | 0.170 | 0.9713% (2848 / 293222) | 0.18% (1 / 542) | 0.00% (0 / 192) | 81.77% (157 / 192) |
| FMR = 0.1% on dev | 0.231 | 0.1095% (321 / 293222) | 0.18% (1 / 542) | 0.00% (0 / 192) | 13.02% (25 / 192) |
| FMR = 0.01% on dev | 0.293 | 0.0061% (18 / 293222) | 0.74% (4 / 542) | 1.04% (2 / 192) | 0.00% (0 / 192) |
| Above every dev impostor score | 0.359 | 0.0000% (0 / 293222) | 1.48% (8 / 542) | 1.04% (2 / 192) | 0.00% (0 / 192) |
| Above every dev impostor score + 0.05 | 0.409 | 0.0000% (0 / 293222) | 4.06% (22 / 542) | 3.65% (7 / 192) | 0.00% (0 / 192) |

Parentheses give the count over the number of trials. FMR: a different person scores at or above θ. FNMR: the same person scores below θ. FNIR: an enrolled person is denied by the gate. FPIR: a person outside the gallery passes the gate. FPIR grows with the gallery; these values are for 192 enrolled people. Rules that need more dev impostor pairs than are available are left out.

## Notes

- Latency depends on machine state. Compare configurations within one run.
- People whose photos do not contain exactly one detected face are left out, which favours cleaner images.
- Table 2 scores are computed with the vertical layout and a plaintext query, where one query returns the whole gallery. The other configurations differ from it by at most the CKKS error shown above.
