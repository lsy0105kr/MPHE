#!/usr/bin/env python3
"""Time of one face embedding extraction (decode, detect, align, recognise, normalise) with the demo's model, on LFW photos and YouTube Faces frames.

The testbench tables start from embeddings that were extracted beforehand, so this time is not in them.
Usage: .venv/bin/python testbench/embedding_time.py [--images 100]   (writes RESULTS_embedding_time.md)
"""
import argparse
import contextlib
import io
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import datasets  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--images', type=int, default=100, help='images to time per dataset (default: 100)')
    args = parser.parse_args()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        embedder = datasets.Embedder(ROOT / 'local', 'buffalo_sc')

    def timed(raw):
        start = time.perf_counter()
        try:
            embedder.embed(raw)
        except ValueError:   # not exactly one face: the detection work was still done
            pass
        return (time.perf_counter() - start) * 1000

    sets = [('LFW photos, one per person', sorted((ROOT / 'local/lfw/lfw').glob('*/*_0001.jpg'))),
            ('YouTube Faces frames, one per video', [sorted(d.glob('*.jpg'))[0] for d in
                                                     sorted((ROOT / 'local/ytf/aligned_images_DB').glob('*/*'))])]
    rows = []
    for name, files in sets:
        files = files[:args.images + 1]
        if len(files) < 2:   # dataset not downloaded on this machine
            continue
        import cv2
        sizes = sorted(cv2.imread(str(f)).shape[0] for f in files[1:])
        timed(files[0].read_bytes())                               # warm-up, not counted
        rows.append((name, f'{sizes[0]} to {sizes[-1]}', [timed(f.read_bytes()) for f in files[1:]]))

    out = ['# Embedding extraction time', '',
           f"- Date: {time.strftime('%Y-%m-%d %H:%M')}",
           '- Model buffalo_sc, detector input 640 x 640, CPU, 2 threads (the settings of the demo and the testbench).',
           '- One call covers image decoding, face detection, alignment, the 512-D embedding and normalisation. '
           'Loading the model is not included.', '',
           '| Input | Image side (pixels) | Images | Median ms | Min ms | Max ms |',
           '| --- | ---: | ---: | ---: | ---: | ---: |',
           *[f'| {name} | {side} | {len(t)} | {np.median(t):.1f} | {min(t):.1f} | {max(t):.1f} |'
             for name, side, t in rows], '',
           'The testbench and experiment timings use embeddings extracted beforehand, so this time is not part of them. '
           'It depends on the machine state.', '']
    (HERE / 'RESULTS_embedding_time.md').write_text('\n'.join(out))
    print('\n'.join(out))


if __name__ == '__main__':
    main()
