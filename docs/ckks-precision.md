# CKKS precision diagnostics — OpenFHE 1.6.1

## Sources verified locally

The installed 1.6.1 source is under `build/openfhe-src`. Relevant upstream version-pinned files:

- [CKKSPackedEncoding API](https://github.com/openfheorg/openfhe-development/blob/v1.6.1/src/pke/include/encoding/ckkspackedencoding.h), GetLogError / GetLogPrecision, lines 281–299.
- [Decode](https://github.com/openfheorg/openfhe-development/blob/v1.6.1/src/pke/lib/encoding/ckkspackedencoding.cpp), lines 315–365 and 399–479: normalization, imaginary/conjugate standard-deviation estimate, minimum floor, CKKS_M_FACTOR adjustment, randomized decoding and FFT projection.
- [Official Fusion](https://github.com/openfheorg/openfhe-development/blob/v1.6.1/src/pke/lib/cryptocontext.cpp), lines 624–665: multi-limb interpolation, slots, NoiseScaleDeg, actual scaling factor, scaling technique and execution mode forwarded to Decode.
- [Rescale](https://github.com/openfheorg/openfhe-development/blob/v1.6.1/src/pke/lib/scheme/ckksrns/ckksrns-leveledshe.cpp), lines 188–205: drops RNS elements, changes level/NoiseScaleDeg and divides the scaling factor.
- [Inner product](https://github.com/openfheorg/openfhe-development/blob/v1.6.1/src/pke/lib/schemebase/base-advancedshe.cpp), lines 366–382: EvalMult followed by EvalSum. These internals are not instrumented by this demo.

## Measured / Estimated / Unavailable

| Metric | Type | Units and interpretation |
| --- | --- | --- |
| Remaining modulus bits | Measured | Bit length of the product of actual remaining RNS moduli, `GetParams()->GetModulus().GetMSB()`. Not a noise budget. |
| Level / RNS limbs / NoiseScaleDeg | Measured | Direct ciphertext metadata. NoiseScaleDeg is not an error magnitude or the number of precision bits lost. |
| GetScalingFactor | Measured | Runtime scale tag Δ; display log2(Δ). Encode already raises its scaling factor by NoiseScaleDeg; do not exponentiate this tag again. |
| Effective scale (current REAL flexible mode) | Measured | For multi-limb FLEXIBLEAUTO/EXT, Decode first multiplies by 2^p/Δ then normalizes by 2^-p, giving net 1/Δ. Thus effective scale is Δ, not fixed 2^50 and not Δ^NoiseScaleDeg. |
| GetLogError | Estimated | Rounded log2 of the implementation's aggregate approximation-error standard-deviation estimate, in its 2^p-normalized Decode/FFT frame. Not the norm/max of a coefficient noise polynomial. |
| GetLogPrecision | Estimated | For REAL: p−GetLogError, with p=encoding plaintext-modulus parameter (50 here). Absolute fractional precision bits for slot approximation, not relative significant bits for every message magnitude. |
| Slot σ | Estimated, derived | `2^(-GetLogPrecision())`. Rounding, a minimum-error floor, the CKKS_M_FACTOR factor and randomized decoding affect the estimate. It is neither a maximum error nor a correctness bound. |
| Coefficient-space error norm / noise polynomial | Unavailable | Not reconstructed, exported or inferred from slot σ or the FP64 residual. |
| Modulus headroom / wraparound safety | Unavailable | No validated coefficient-norm/correctness bound is measured. Q−scale−an error-bit guess is not presented as a budget. |
| Observed output error | Measured reference discrepancy | abs(decoded score − FP64 reference), separate from the official estimate. No requirement that it equal or lie below one estimated σ. |

The estimate is only enabled for the source-verified multi-limb REAL flexible-scaling EXEC_EVALUATION path. Unsupported normalization/modes or nonfinite/error API returns produce Unavailable, never zero. The demo does not switch to EXEC_NOISE_ESTIMATION, change CKKS parameters, or disable the library's decoding safeguards.

## Bar semantics

The bar runs MSB → LSB. Blue is the conceptual unit-reference scaled-slot message Δ×m, using m=1 as the axis reference. It is **not a map of c0/c1 storage**, and does not assert the actual coefficient magnitude or a message's relative significant-bit count.

For an estimated absolute precision P, σ_slot≈2^-P. Expressing this estimate in scaled-slot units gives log2(Δ σ_slot)=log2Δ−P. The translucent red overlay covers that low-order range of the blue reference bar; the quantities overlap and are not separate storage areas. The red range is a standard-deviation-based schematic, not a maximum-error support interval. No coefficient-space noise size is calculated from it.

Each stage uses its own measured scale axis (the left label explicitly shows 2^log2Δ). Equal visual widths across stages therefore do not imply equal absolute error. There is no monotonic noise animation or decryption-safe / decision-guaranteed indicator. Q is reported separately, and modulus headroom remains Unavailable. Score margin to threshold is an observed margin, not a certified decision bound.

## Real checkpoints and optional cost

Diagnostics run on every Match frame; the demo no longer has a Precision debug option. Input encryption and the final EvalInnerProduct result are real observable checkpoints. Multiplication/rescale/sum intermediate states remain explicitly Unavailable; no duplicate substitute multiplication or synthetic trajectory is generated.

Final precision metrics are read from the normal official Fusion plaintext, after the core timer. Input precision needs one extra diagnostic N-of-N Lead/Main/Fusion over the preserved encrypted query. Its plaintext and raw polynomial are not returned. Both metric collection and diagnostic input decryption are timed under `precision_diagnostics_ms`, outside `fp64_ms`, `ckks_core_ms`, `worker_query_total_ms`, and the existing matching/Fusion phase timers. Overall server/IPC wall time does include diagnostics. The worker flag still defaults off for direct callers (absent estimates and duration are null); the demo server always sets it. All core paths retain the official N-share Fusion, persistent keys/ciphertexts, 512 slots and EvalInnerProduct(...,512); no full-secret object or bootstrap is introduced.

The diagnostic payload is observer-only. The explicit Gate result object is unchanged and contains no input embedding, plaintext diagnostic vector, secret share or raw decrypted polynomial. The simulator still lacks process isolation as documented in the main guide.

## Observed run (randomized estimates vary)

A 3-party synthetic Walsh check observed FLEXIBLEAUTOEXT:

| Checkpoint | Q bit length | Level | RNS limbs | NoiseScaleDeg | log2 Δ | LogError | Precision |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Encrypted input | 230 | 0 | 5 | 2 | 69.0875 | 10 | 40 bits |
| Final inner product | 211 | 1 | 4 | 2 | 100.0000 | 10 | 40 bits |

These are one run's actual values, not prescribed constants. The final API-derived slot sigma was 9.095e-13; the same score's observed abs(CKKS-FP64) residual was 2.425e-12. They measure different things and are not assumed equal. Estimation uses all decoded slots, not a per-slot maximum or a bound for the score alone.

Verification covers API identities (Precision+LogError=p), actual Q/scale/NoiseScaleDeg, optional diagnostic on/off without changing worker/key generation, absence of intermediate estimates/headroom, and numerical score tolerance 1e-4. Raw fixture: ignored `local/webcam/ckks-visualization-verification.results.json`; log `/tmp/mphe-precision-all.log`. CMake build, all 17 Python tests (including real-face HTTP diagnostics), and the four Node UI/model checks passed. The worker regression runs 2/3/4/8 parties and checks incremental add/remove, reuse and restart, FP64/CKKS decisions and the 1e-4 score tolerance.
