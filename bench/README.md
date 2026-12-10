# Query latency benchmark

Measures CKKS core time across three axes: packing layout (none, horizontal, vertical), query path (plaintext or encrypted query), and the number of people enrolled in company A.

## Run

```bash
./bench/run.sh                               # all layouts, 1/10/100 people, 3 parties, 5 repeats (about 6 min)
./bench/run.sh --sizes 1,5,20,50
./bench/run.sh --packings none,horizontal
./bench/run.sh --parties 8 --repeats 3
./bench/run.sh --no-write                    # print only
```

A run overwrites [`RESULTS.md`](RESULTS.md) and `latest.json`.

## Method

- One persistent C++ worker per layout. Both query paths use the same joint keys and the same encrypted gallery.
- Embeddings are seeded synthetic unit vectors. CKKS cost does not depend on the values, so no face data is needed.
- The query is person 0 mixed with noise (cosine about 0.78), so every gallery size has one match.
- Each cell is the median of several queries. Scores and decisions are checked against FP64.
- Core time covers query encode/encrypt, matching, all-party partial decryption, Fusion and the decision. Face extraction, key setup and packing rebuild are excluded.

## Limits

- Sequential, single process, no network.
- The worker runs with `OMP_NUM_THREADS=2`.
- Absolute times depend on machine state. On the same laptop, layout none took about 100 ms per person on 12/9 and 150 to 200 ms on the afternoon of 12/10. Use the ratios between layouts, and re-run on the presentation machine for numbers you intend to quote.
