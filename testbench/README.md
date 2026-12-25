# Testbench

The [summary](SUMMARY.md) describes the experimental method and main results. The [final report experiment guide](../docs/final-report-experiments.md) identifies the historical measurements used in the report. To run the current testbench on real face embeddings, complete the [worker build](../README.md#environment-and-build) and [dataset setup](#dataset), then run from the repository root.

```bash
./testbench/run.sh --no-write
```

It answers four questions:

1. Does matching with one ciphertext per person scale? (Table 1, layout `none`)
2. What do the packing layouts trade off? (Table 1, latency against enrollment-change cost)
3. What does encrypting the query cost? (Table 1, `encrypted` against `plaintext`)
4. How should the threshold be chosen? (Table 2)

## Options

```bash
./testbench/run.sh --no-write --sizes 1,16,17,64  # people per company in table 1
./testbench/run.sh --no-write --packings horizontal,diagonal
./testbench/run.sh --no-write --queries 10        # queries per cell (default 20)
./testbench/run.sh --no-write --threshold 0.4     # the "Demo default" rule in table 2
./testbench/run.sh --no-write --dataset koin --dataset-dir local/koin/train
./testbench/run.sh --no-write --table2-only       # evaluate threshold rules
./testbench/run.sh --no-write --table2-only --fresh  # regenerate CKKS scores first
```

The full LFW run historically took about 1 h 45 min with an empty cache and about 1 h 20 min with caches. With `--no-write` the report is printed and ignored caches under `local/` can be populated. A run that omits `--no-write` rewrites [`RESULTS.md`](RESULTS.md) and [`latest.json`](latest.json).

## Table 1. Packing layout × query × gallery size

| Axis | Values |
| --- | --- |
| Layout | `none`, `horizontal`, `vertical`, `diagonal` |
| Query | encrypted, plaintext |
| People per company | 1, 8, 16, 17, 32, 64 (three companies) |

One ciphertext has 8192 slots and holds 16 embeddings of 512 dimensions. The sizes straddle that boundary: with the horizontal layout 1, 8 and 16 people per company cost the same, and 17 doubles it, while the unpacked layout grows with every person.

| Column | Meaning |
| --- | --- |
| Latency | CKKS core time of one query against the whole gallery: query encode/encrypt, encrypted matching, partial decryption by every company, Fusion, decision. Median, with min and max |
| Result ciphertexts | ciphertexts the companies must partially decrypt |
| Enrollment change | encryption time caused by adding one employee to company A |
| Max CKKS error | largest difference between a CKKS score and the unencrypted FP64 score |

How a cell is measured:

- The first photo of the first `3 × n` people is enrolled, assigned to companies round-robin.
- Up to 20 queries: the second photos of 10 enrolled people spread over the gallery, and 10 people outside it. With one person per company only 3 enrolled queries exist.
- Each query runs encrypted and as plaintext back to back, so machine drift affects both equally.
- For the enrollment change, one more person is added to company A, the next query pays the re-encryption, and the person is removed again.

Layouts:

| Layout | Database | Query circuit |
| --- | --- | --- |
| `none` | one person per ciphertext | 1 multiplication, 9 rotations per person |
| `horizontal` | 16 people per ciphertext, per company | per block: 1 multiplication, 9 rotations, slot mask |
| `vertical` | ciphertext k = coordinate k of everyone (512 ciphertexts) | 512 scalar multiplications; an encrypted query needs 512 query ciphertexts and 512 ciphertext multiplications |
| `diagonal` | HyDia: ciphertext i = i-th diagonal of each 512×512 block (512 ciphertexts) | query rotated 511 times, 512 multiplications, one relinearization |

The diagonal layout here uses a single joint rotate-by-one key applied 511 times, not HyDia's 511 keys or the BSGS variant.

## Table 2. Threshold rules

Every score in this table is produced by the encrypted pipeline: all people are enrolled, each is queried with their second photo, and the scores are jointly decrypted.

- People are split in two halves by index. θ is chosen on the dev half and applied to the test half.
- FMR and FNMR are counted over every pair of test people.
- FNIR and FPIR use a gate with 192 enrolled test people, queried by those 192 people (FNIR) and by 192 other test people (FPIR).

| Rule | How θ is chosen |
| --- | --- |
| Demo default | the `--threshold` value |
| Equal error rate | FNMR = FMR on dev |
| FMR = 1%, 0.1%, 0.01% | the matching quantile of dev impostor scores |
| Above every dev impostor score | just above the highest dev impostor score, and that plus 0.05 |

| Metric | Meaning |
| --- | --- |
| FMR | a different person scores at or above θ (1:1) |
| FNMR | the same person scores below θ (1:1) |
| FNIR | an enrolled person is denied by the gate |
| FPIR | a person outside the gallery passes the gate |

FPIR grows with the gallery size; the table reports it for 192 enrolled people.

The scores are computed with the vertical layout and a plaintext query, because one query then returns the whole gallery in a single ciphertext (about 1.3 s per person, 25 min for LFW). The other configurations differ from it only by the CKKS error in table 1, which is far below the distance between any score and θ. The scores are cached in `local/testbench-<dataset>-<model>-ckks.npy`.

## Dataset

A dataset is a folder with one sub-folder per person. The first photo is enrolled and the second is the query; people without two single-face photos are skipped. Embeddings use the demo's face model (`buffalo_sc`) and are cached in `local/testbench-<dataset>-<model>.npz`. The default is LFW under `local/lfw/lfw`.

## Limits

- Sequential, single process, `OMP_NUM_THREADS=2`, no network. Face detection and embedding time is not included.
- Latency varies with machine state; compare configurations within one run.
- Skipping photos without exactly one detected face favours cleaner images.
- Scores are decrypted and compared with θ in plaintext. There is no encrypted comparison.

## Run everything

`run_all.sh` runs this testbench, the dynamic membership benchmark, the experiments in [`experiments/`](../experiments/README.md), the 16-frame packing measurement and the embedding timing in order, then assembles `RESULTS.md` from the result files.

```bash
./testbench/run_all.sh              # every step
./testbench/run_all.sh exp1 exp3    # only these steps
./testbench/run_all.sh results      # only assemble RESULTS.md from the result files already there
```

| Step | What runs | Needs | About |
| --- | --- | --- | --- |
| `tables` | `run.sh` (tables 1 and 2) | `local/lfw/lfw`, the main build | 1 h 20 min (1 h 45 min the first time) |
| `dynamic` | `run_dynamic_membership.sh --repeats 5 --followups 5` | the main build | minutes |
| `exp1` | builds and runs experiment 1 | the scores cached by `tables` | 5 min |
| `exp2a` | experiment 2, scores disclosed | the embeddings cached by `tables` | 10 min |
| `pack16` | `pack16/run.py` | `.venv/bin/pip install openfhe==1.6.1.0.22.4` | 8 min |
| `embedding_time` | `embedding_time.py` | `local/lfw/lfw` (YouTube Faces frames are timed too when present) | 1 min |
| `exp2b` | experiment 2, one bit disclosed | the embeddings cached by `tables` | 2 min |
| `exp3` | experiment 3 | the scores cached by `tables`, the attack margins saved by `exp2b` | under 1 min |
| `exp4` | experiment 4 | `local/lfw/lfw`, the embeddings cached by `tables` | 1 h 10 min |
| `ytf_prep` | `experiments/ytf_prep.py` (select, extract, embed, merge) | `local/ytf/aligned_images_DB`, or `YTF_ARCHIVE=path/to/aligned_images_DB.tar.gz` | several hours in one process; skipped when `local/ytf/emb-buffalo_sc.npz` exists |
| `exp5`, `exp7`, `exp6` | experiments 5, 7, 6 | the cache written by `ytf_prep` | a few minutes |
| `results` | assembles `RESULTS.md` | | seconds |

- The steps always run in this order, whatever the order of the arguments. `results` runs at the end of every call.
- The first six steps are timed: run them on an idle machine.
- A step whose data is missing is skipped and reported. A step that fails does not stop the later ones. Logs go to `local/logs/run_all/`.
- The steps rewrite tracked result files (`RESULTS.md`, each experiment's `RESULTS.md` and `results.json`). Use a scratch checkout to keep the recorded results.
- The dynamic benchmark writes under `local/dynamic-membership-bench/`; `RESULTS.md` takes the newest run there, or the recorded `RESULTS_dynamic_membership.md` when there is none.
- The times are from one run and are only a guide.

## Additional measurements

- For joins, leaves, and ciphertext reuse, see the [dynamic membership benchmark](RESULTS_dynamic_membership.md) and run `./testbench/run_dynamic_membership.sh --help` for its options.
- For the separate approximate aggregate circuit, see the [report's historical benchmark](../docs/final-report-experiments.md#45-approximate-aggregate-circuit) and the [follow-up results](../experiments/exp1_compare_depth/RESULTS.md).
- For 16 frames in one query by packing layout (single key, OpenFHE Python package), see the [packing results](pack16/RESULTS.md) and [`pack16/run.py`](pack16/run.py).
- For the face-embedding stage, see the [embedding extraction timings](RESULTS_embedding_time.md). Run `.venv/bin/python testbench/embedding_time.py` after preparing the model and datasets.
