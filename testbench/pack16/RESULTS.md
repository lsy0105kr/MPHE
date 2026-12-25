# 16 frames in one query: packing layouts

- Date: 2026-12-25 20:37
- 192 enrolled people, 512-D random unit vectors, 5 repetitions per row, OMP_NUM_THREADS=2
- OpenFHE Python package 1.6.1.0, CKKS, ring dimension 16384, depth 3, scale 2^50, 128-bit, one key
- A time covers building the query, the encrypted inner products and decryption. Median over the repetitions.

## Encrypted query, median seconds

| Layout | 1 frame | 16 frames |
| --- | ---: | ---: |
| No packing (one person per ciphertext; for 16 frames the person is repeated 16 times) | 13.65 | 13.03 |
| Horizontal (16 people per ciphertext; 16 frames take 16 shifted queries) | 0.84 | 13.21 |
| Vertical (one ciphertext per coordinate) | 7.19 | 7.20 |

## All measurements

| Layout | Frames | Query | Median ms | Min ms | Max ms | Max error |
| --- | ---: | --- | ---: | ---: | ---: | ---: |
| no packing | 1 | plaintext | 11938 | 11563 | 12481 | 9.34e-12 |
| no packing | 1 | encrypted | 13653 | 13101 | 14279 | 1.22e-11 |
| horizontal | 1 | plaintext | 772 | 759 | 824 | 1.52e-11 |
| horizontal | 1 | encrypted | 842 | 838 | 897 | 1.42e-11 |
| horizontal (16 shifted queries) | 16 | plaintext | 11881 | 11709 | 12385 | 2.02e-11 |
| horizontal (16 shifted queries) | 16 | encrypted | 13214 | 12875 | 13439 | 2.01e-11 |
| one person x16 | 16 | plaintext | 11714 | 11574 | 11828 | 1.81e-11 |
| one person x16 | 16 | encrypted | 13028 | 12831 | 13308 | 2.32e-11 |
| vertical | 1 | plaintext | 988 | 871 | 1058 | 1.24e-11 |
| vertical | 16 | plaintext | 2731 | 2473 | 2833 | 1.93e-11 |
| vertical | 1 | encrypted | 7187 | 6255 | 7309 | 1.83e-11 |
| vertical | 16 | encrypted | 7203 | 7018 | 7310 | 2.57e-11 |

## Limits

- One key and no partial decryption: the times are not the query times of the three-company pipeline in tables 1 and 2.
- Random vectors: no accuracy is measured, only time and the CKKS error against the plaintext inner product.
- Latency depends on machine state. Compare the rows within one run.
