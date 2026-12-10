# Demo evaluation testbench

Runs the demo's matching pipeline on real face embeddings and reports accuracy, CKKS error and latency. The demo UI does not expose these comparisons; this folder does.

## Run

```bash
./testbench/run.sh                                   # LFW, 10/100/1000 people, all layouts
./testbench/run.sh --sizes 10,50,200 --queries 20
./testbench/run.sh --threshold 0.4
./testbench/run.sh --packings horizontal,vertical
./testbench/run.sh --dataset koin --dataset-dir local/koin/train    # any folder of per-person sub-folders
./testbench/run.sh --no-write                        # print only
```

A run overwrites [`RESULTS.md`](RESULTS.md) and `latest.json`. The first run on a dataset extracts embeddings (about 0.15 s per photo) and caches them in `local/testbench-<dataset>-<model>.npz`.

## What it reports

1. **Dataset accuracy and CKKS error.** 1:1 rates over every pair for a sweep of thresholds, the largest CKKS error seen, the smallest distance between a best score and θ, and how many decisions CKKS changed.
2. **Gallery size.** Gate error rates, CKKS error and latency as the number of enrolled people grows.
3. **Plaintext query vs encrypted query.** Latency and error of `plain q × Enc(x)` against `Enc(q) × Enc(x)`.
4. **Horizontal vs vertical packing.** Latency by stage, rebuild cost and result-ciphertext count per gallery size.

## Metrics

| Metric | Meaning | Computed on |
| --- | --- | --- |
| FNMR | same person scores below θ (1:1) | plaintext scores, all genuine pairs |
| FMR | different person scores at or above θ (1:1) | plaintext scores, all impostor pairs |
| FNIR | an enrolled person is denied by the gate | plaintext best score over the gallery, all enrolled queries |
| FPIR | a person outside the gallery passes the gate | plaintext best score over the gallery, all outsider queries |
| Max CKKS error | largest abs(CKKS score − FP64 score) | sampled encrypted queries |
| Min margin to θ | smallest abs(best score − θ) | plaintext, all queries |
| CKKS mismatches | queries where the CKKS and FP64 decisions differ | sampled encrypted queries |
| Core ms | query encode/encrypt, matching, partial decryption, Fusion, decision | sampled encrypted queries, median |

FNMR/FMR are the ISO/IEC 19795-1 terms for 1:1 comparison and FNIR/FPIR the terms for 1:N search, which is what the gate does. Accuracy is a property of the face model and θ, so it is computed on plaintext scores over the whole dataset. CKKS only matters if its error moves a score across θ; the error, margin and mismatch columns measure exactly that on the encrypted path.

## Method

- A dataset is a folder with one sub-folder per person. The first photo is enrolled and the second is the query. People without two single-face photos are skipped.
- People are assigned to companies round-robin. The gallery of size M is the first M people.
- Each configuration (layout, size, query path) runs `--queries` encrypted queries: half are enrolled people's second photos, half are people outside the gallery. The two query paths run back to back for each query.
- The unpacked layout is skipped above `--none-max` people (default 100) because one query costs about 0.1 s per person.
- θ defaults to 0.5, the demo default. It is not tuned on a held-out set.

## Limits

- Sequential, single process, `OMP_NUM_THREADS=2`, no network. Face detection and embedding time is not included.
- With N enrolled people only `people − N` outsider queries exist, so FPIR at the largest size rests on few queries.
- Latency varies with machine state; compare within one run.
