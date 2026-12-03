# Threshold output and whole-database validation: design and current limits

Date: 2026-12-03. This note records the implementation investigation for items 3 and 4. It does not claim those security features are implemented.

## Existing implementation

The C++ executable is still the OpenFHE v1.6.1 N-of-N CKKS baseline. Every company contribution and the full `MultipartyDecryptFusion` result live in one process. Fusion produces the numeric CKKS score before the local demo applies the threshold. The ArcFace extraction and `--benchmark` paths remain regression baselines and do not provide a gate-only bit output or threshold access structure.

## Required output protocol

The output circuit must operate on encrypted scores and produce an encrypted bit before any decryption contribution is requested. A suitable design is a CKKS approximate comparison circuit over `score - threshold`, followed by an encrypted OR over all approved templates. A threshold decryption/output protocol then releases only that one bit. Its parameters need a declared decision margin around the threshold: approximate CKKS comparison cannot promise an exact discontinuous comparison for arbitrarily close values. The circuit must be evaluated at values on both sides of the margin and at the boundary, with disagreement behavior specified (for example, reject an ambiguous result).

An alternative is CKKS-to-MPC conversion: each company contributes a masked share of the encrypted value to an MPC session; the MPC parties compare the secret-shared score and return a bit. Such a protocol must specify the masks, who learns each share, authenticated/private channel assumptions, malicious-party checks, and how the output is bound to the evaluated ciphertext. No such conversion is present in OpenFHE v1.6.1's CKKS API. Calling `MultipartyDecryptFusion` and suppressing the score after reading it is explicitly insufficient.

## 2-of-3 key requirement

OpenFHE v1.6.1 CKKS threshold parameters do not implement a t-of-n decryption structure. In the installed v1.6.1 headers, `SetThresholdNumOfParties` is documented as not applicable to CKKS and throws. The CKKS multiparty examples provide additive N-of-N key shares; dropping one participant cannot complete decryption, and reconstructing that participant's existing share would violate the stated requirement.

Therefore, 2-of-3 needs a different cryptographic backend or a reviewed threshold-MHE construction that supports threshold key generation for the same encryption key. It must be tested for all three pairs, one-party insufficiency, and the C-owned-template query while C is offline. Simply collecting two approvals is not a cryptographic threshold decryption protocol.

## Whole-database verification protocol

For a real independent-recomputation design, each participating honest company needs a locally held, independently approved encrypted snapshot with stable unique entry identifiers and a version. Before releasing an output-protocol contribution, it must:

1. Validate that the request refers to that snapshot version and contains exactly the approved identifier set, with no missing or duplicate identifiers. A Gate-provided hash alone is not evidence of the evaluated database.
2. Recompute the full matching circuit from the same encrypted query and its locally held snapshot, using the same threshold, comparison circuit, and tie/ambiguous-result policy.
3. Verify that the requested encrypted output is bound to that recomputation. The comparison must be cryptographic or use a sound proof; comparing only request metadata or a log is insufficient.
4. Participate in the one-bit output protocol only after all checks pass.

This is independent recomputation, not a SNARK. An implementation also needs a threat model for snapshot approval, query identity/binding, ciphertext canonicalization or equality proof, replay prevention, and the protocol transcript. A participant that refuses remains an availability failure; it must not cause another participant to reveal its long-term key share.

## API evidence and implementation status

- OpenFHE v1.6.1 `MultipartyDecryptFusion` is a score-recovery API in the current CKKS flow; it does not provide a one-bit output mode.
- OpenFHE v1.6.1's CKKS threshold-party-count setting is unsupported, so its current additive N-of-N key cannot be turned into 2-of-3 by configuration.
- The official CKKS-to-FHEW scheme-switch key generation path takes a full `KeyPair`; it is not a drop-in multiparty conversion protocol.
- A separate backend investigation found Lattigo v5.0.7 threshold-sharing and CKKS comparison APIs, but its documented threshold construction uses Shamir-share setup plus an active-party conversion to additive shares for collective key generation. Its CKKS comparison example uses bootstrapping. No independent-process, score-hiding end-to-end protocol has yet been integrated or validated here; adding only those primitives would not establish the requested security properties.

No test in this repository currently establishes a hidden-score one-bit output, 2-of-3 availability, one-party non-output, C-offline matching, or independent full-database verification. The existing 3-party output still reveals numeric scores through Fusion. The next implementation must either add a reviewed threshold-MHE/MPC backend and exercise it across separate localhost processes, or report the unsupported protocol operation rather than relabel the current N-of-N baseline.

## Regression run during this investigation

Commands run:

```sh
cmake --build build -j2
OMP_NUM_THREADS=2 ./build/mpckks_membership --parties 3
```

Both commands succeeded. The existing N-of-N simulation passed its 3-template and 48-template profiles. Maximum FP64-vs-CKKS absolute errors were `2.40293883491e-12` and `6.70955703456e-12`; all expected allow/reject decisions matched. This run still used one process and official Fusion to recover every numeric score. It is only a regression check for the preserved baseline, not evidence for any of the new security properties.
