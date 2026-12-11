# Demo evaluation testbench

Runs the demo's matching pipeline on real face embeddings and reports accuracy, CKKS error and latency. The demo UI does not expose these comparisons; this folder does.

## Run

```bash
./testbench/run.sh                                   # LFW, 10/100/1000 people, all layouts
./testbench/run.sh --sizes 10,50,200 --queries 20
./testbench/run.sh --threshold 0.4
./testbench/run.sh --packings horizontal,vertical
./testbench/run.sh --dataset koin --dataset-dir local/koin/train    # any folder of per-person sub-folders
./testbench/run.sh --skip-full-ckks                  # skip scoring every pair under CKKS (saves about 25 min)
./testbench/run.sh --fresh                           # recompute the cached encrypted scores
./testbench/run.sh --no-write                        # print only
```

A run overwrites [`RESULTS.md`](RESULTS.md) and `latest.json`. The first run on a dataset extracts embeddings (about 0.15 s per photo) and scores every pair under CKKS (about 1.3 s per person). Both are cached under `local/` (`testbench-<dataset>-<model>.npz` and `-ckks.npy`), so later runs, for example with another `--threshold`, take about 15 minutes.

## Naive evaluation

```bash
./testbench/naive.sh                  # LFW, 50 people, θ = 0.5 (about 20 min)
./testbench/naive.sh --people 100 --threshold 0.4
```

One table: every packing layout (none, horizontal, vertical, and the HyDia diagonal layout) with the query encrypted or in the clear, plus an unencrypted row. Columns are latency, result ciphertexts, FNMR, FMR, maximum CKKS error and the number of decisions that differ from the unencrypted ones. The first N people are enrolled and each is queried with a second photo, so all N × N scores of a row come from that configuration's encrypted pipeline. Results go to [`NAIVE.md`](NAIVE.md) and `naive.json`. The unpacked layout makes the run time grow with N².

The rest of this page describes the full evaluation (`run.sh`).

## What it reports

1. **No encryption vs CKKS.** Every pair is scored twice, by plain FP64 dot products and by the encrypted pipeline. FNMR and FMR are reported for both over a sweep of thresholds, with the number of pairs whose decision changed and the largest score difference.
2. **Gallery size.** Gate error rates predicted from section 1 (FPIR = 1 − (1 − FMR)^N, FNIR ≈ FNMR) next to the rates counted on the data, plus CKKS error and latency as the gallery grows.
3. **Query in the clear vs encrypted query.** Both use the encrypted database; the Gate either multiplies its camera embedding in as a plaintext or encrypts it first.
4. **Horizontal vs vertical packing.** Latency by stage, rebuild cost and result-ciphertext count per gallery size.
5. **Choosing the threshold.** People are split in two halves. θ is chosen on one half by several rules (demo default, equal error rate, fixed FMR targets, above every impostor score) and the number of same-person and different-person pairs that pass is counted on the other half, without encryption and under CKKS.

## Metrics

| Metric | Meaning | Computed on |
| --- | --- | --- |
| FNMR | same person scores below θ (1:1) | all genuine pairs, unencrypted and CKKS |
| FMR | different person scores at or above θ (1:1) | all impostor pairs, unencrypted and CKKS |
| FNIR | an enrolled person is denied by the gate | predicted from FNMR; counted on unencrypted best scores |
| FPIR | a person outside the gallery passes the gate | predicted from FMR; counted on unencrypted best scores |
| Max CKKS error | largest abs(CKKS score − FP64 score) | sampled encrypted queries |
| Min margin to θ | smallest abs(best score − θ) | plaintext, all queries |
| CKKS mismatches | queries where the CKKS and FP64 decisions differ | sampled encrypted queries |
| Core ms | query encode/encrypt, matching, partial decryption, Fusion, decision | sampled encrypted queries, median |

FNMR/FMR are the ISO/IEC 19795-1 terms for 1:1 comparison and FNIR/FPIR the terms for 1:N search, which is what the gate does. When no impostor pair reaches θ, the FMR used in the FPIR prediction is the rule-of-3 upper bound 3 / (impostor pairs).

## Method

- A dataset is a folder with one sub-folder per person. The first photo is enrolled and the second is the query. People without two single-face photos are skipped.
- People are assigned to companies round-robin. The gallery of size M is the first M people.
- Each configuration (layout, size, query path) runs `--queries` encrypted queries: half are enrolled people's second photos, half are people outside the gallery. The two query paths run back to back for each query.
- The unpacked layout is skipped above `--none-max` people (default 100) because one query costs about 0.1 s per person.
- θ defaults to 0.5, the demo default. Sections 1 to 4 use that value on every person; only section 5 chooses θ on one set of people and checks it on another.
- The full encrypted scoring in section 1 uses the vertical layout, where one query returns the scores of the whole gallery. The other layouts are checked on the sampled queries of sections 2 to 4.

## Limits

- Sequential, single process, `OMP_NUM_THREADS=2`, no network. Face detection and embedding time is not included.
- With N enrolled people only `people − N` outsider queries exist, so FPIR at the largest size rests on few queries.
- Latency varies with machine state; compare within one run.
