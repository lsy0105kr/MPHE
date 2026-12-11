# CKKS precision and error diagnostics (OpenFHE 1.6.1)

The 오차·진단 tab shows two different things.

| Panel | Kind | What it shows |
| --- | --- | --- |
| CKKS 오차 누적 · 단계별 실측 | measured | difference between each stage's decrypted ciphertext and the FP64 value of the same stage |
| CKKS 정밀도 추정 · MSB → LSB | estimated | the error estimate OpenFHE computes during decoding |

Both run on every match and are timed separately (`precision_diagnostics_ms`), outside the core timers. They are observer-only and never enter the Gate result object.

## Measured error per stage

![Measured error per stage](images/error-stages.png)

For the best-scoring template the worker re-runs the pipeline one stage at a time, decrypts each intermediate ciphertext with an N-of-N Lead/Main/Fusion, and compares it with the plaintext computation.

| Layout | Stages |
| --- | --- |
| none | enrollment ciphertext, (query ciphertext), slot-wise product, 512-slot sum |
| horizontal | block ciphertext, (query ciphertext), slot-wise product, block sums, slot mask |
| vertical | column ciphertext, (query coordinate ciphertext), running sum of products at 1, 8, 64 and 512 terms |
| diagonal | diagonal ciphertext, (query ciphertext), running sum of products at 1, 8, 64 and 512 terms |

Reading it:

- Each row is the error accumulated up to that stage, not what that stage added. `×N` is the ratio to the first row.
- Bars are on a log axis. The right end is the decision margin `|score − τ|`, or the 1e-4 tolerance if the margin is smaller.
- Early rows overstate the ciphertext error. Each party adds noise during partial decryption (OpenFHE default, standard deviation 2^20). A fresh ciphertext has a scale near 2^69, so that noise dominates the measurement. After the multiplication the scale is 2^100 and it is negligible. This is why the product row can be smaller than the input rows.
- Stages compare different numbers of slots (the horizontal block-sum row checks score slots only, the mask row all 8192). RMS depends on that count, so compare maximum error across stages.
- The stage where error actually accumulates is the 512-slot sum.

With a single multiplication the final error is around 1e-11. A deep encrypted-comparison circuit would change this picture.

## Official precision estimate

![Precision estimate panel](images/ckks-precision.png)

| Metric | Type | Meaning |
| --- | --- | --- |
| Remaining Q bits | measured | bit length of the product of the remaining RNS moduli; not a noise budget |
| Level / RNS limbs / NoiseScaleDeg | measured | ciphertext metadata; NoiseScaleDeg is not an error magnitude |
| Effective scale | measured | runtime scale Δ, shown as log2(Δ) |
| Precision (absolute) | estimated | `GetLogPrecision()`: absolute fractional bits of the slot approximation |
| Slot σ | derived | `2^(-precision)`; a standard-deviation estimate, not a maximum or a correctness bound |
| Modulus headroom | unavailable | no coefficient-norm or correctness bound is measured |

- The blue bar is a unit reference message Δ×1. The red hatch is the estimated low-order influence, `log2Δ − precision` bits. They overlap and do not depict c0/c1 storage.
- Two checkpoints are available: after query encryption and after evaluation/Fusion. With a plaintext query the first one is empty.
- Each checkpoint has its own scale axis, so bar widths are not comparable across checkpoints.
- The estimate is shown only where the decoder normalization was checked in the source (multi-limb, REAL, FLEXIBLEAUTO/EXT, EXEC_EVALUATION). Otherwise the panel says unavailable.

## Sources

Based on the 1.6.1 source under `build/openfhe-src`.

- [CKKSPackedEncoding](https://github.com/openfheorg/openfhe-development/blob/v1.6.1/src/pke/include/encoding/ckkspackedencoding.h): `GetLogError`, `GetLogPrecision`
- [Decode](https://github.com/openfheorg/openfhe-development/blob/v1.6.1/src/pke/lib/encoding/ckkspackedencoding.cpp): normalization and standard-deviation estimate
- [MultipartyDecryptFusion](https://github.com/openfheorg/openfhe-development/blob/v1.6.1/src/pke/lib/cryptocontext.cpp)
- [Partial decryption noise](https://github.com/openfheorg/openfhe-development/blob/v1.6.1/src/pke/lib/schemerns/rns-multiparty.cpp): the default path adds a Gaussian with `NoiseFlooding::MP_SD` (2^20). The demo does not enable `NOISE_FLOODING_MULTIPARTY`.

## Observed run, 2026-12-10

3 parties, horizontal layout, encrypted query, 37 enrollments. Encryption is randomized, so values vary between runs.

| Stage | Max error | Level | Scale |
| --- | ---: | ---: | ---: |
| Block ciphertext | 8.0e-12 | 0 | 2^69.1 |
| Query ciphertext | 7.6e-12 | 0 | 2^69.1 |
| Slot-wise product | 7.0e-12 | 1 | 2^100.0 |
| Block sums | 1.1e-11 | 1 | 2^100.0 |
| Slot mask | 1.4e-11 | 2 | 2^100.0 |
