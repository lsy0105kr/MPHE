# Embedding extraction time

- Date: 2026-12-24 18:04
- Model buffalo_sc, detector input 640 x 640, CPU, 2 threads (the settings of the demo and the testbench).
- One call covers image decoding, face detection, alignment, the 512-D embedding and normalisation. Loading the model is not included.

| Input | Image side (pixels) | Images | Median ms | Min ms | Max ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| LFW photos, one per person | 250 to 250 | 100 | 34.5 | 20.4 | 96.9 |
| YouTube Faces frames, one per video | 244 to 399 | 100 | 42.4 | 22.4 | 68.9 |

The testbench and experiment timings use embeddings extracted beforehand, so this time is not part of them. It depends on the machine state.
