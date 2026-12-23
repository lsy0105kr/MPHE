"""Shared helpers for the final-report experiments: face embedding and caching.

Reuses scripts/datasets.Embedder (buffalo_sc, detect, align, L2-normalize). An image that does not
contain exactly one detectable face is recorded as a failure (FTA), with the reason, and kept out of
the embeddings. Nothing here writes faces to disk; only embeddings and bookkeeping.
"""
import contextlib
import io
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import datasets  # noqa: E402


def _status(message):
    if 'decode' in message:
        return 'decode_fail'
    if 'detected 0' in message:
        return 'no_face'
    if 'detected' in message:
        return 'multi_face'
    return 'invalid'


def embed_paths(paths, model='buffalo_sc', label='embed'):
    """Embed each image path once. Returns (embeddings[N,512] float32, status[N] of 'ok'/reason).

    Failures get a zero row and a reason; callers select rows where status == 'ok'.
    """
    paths = [Path(p) for p in paths]
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        embedder = datasets.Embedder(ROOT / 'local', model)
    vectors = np.zeros((len(paths), 512), dtype=np.float32)
    status = np.empty(len(paths), dtype=object)
    start = time.perf_counter()
    for i, path in enumerate(paths):
        try:
            vectors[i], _ = embedder.embed(path.read_bytes())
            status[i] = 'ok'
        except ValueError as exc:
            status[i] = _status(str(exc))
        except Exception:  # noqa: BLE001  undecodable or model error: count as a failure, keep going
            status[i] = 'error'
        if (i + 1) % 500 == 0:
            rate = (i + 1) / (time.perf_counter() - start)
            print(f'[{label}] {i + 1}/{len(paths)}  {rate:.1f} img/s  ok={int((status[:i + 1] == "ok").sum())}',
                  flush=True)
    return vectors, status.astype(str)


def cache_embeddings(cache_path, paths, names, model='buffalo_sc', label='embed', extra=None):
    """Embed `paths` (with parallel `names`) and save to cache_path.npz, reusing it if already complete."""
    cache_path = Path(cache_path)
    if cache_path.is_file():
        print(f'[{label}] reusing {cache_path.name}', flush=True)
        return np.load(cache_path, allow_pickle=True)
    vectors, status = embed_paths(paths, model, label)
    data = dict(paths=np.array([str(p) for p in paths]), names=np.array(names),
                embeddings=vectors, status=status, model=model, **(extra or {}))
    np.savez(cache_path, **data)
    ok = int((status == 'ok').sum())
    print(f'[{label}] done: {ok}/{len(paths)} ok, cached to {cache_path}', flush=True)
    return np.load(cache_path, allow_pickle=True)


def lfw_all_paths():
    """All LFW image paths with their person name, sorted."""
    root = ROOT / 'local/lfw/lfw'
    paths, names = [], []
    for person in sorted(d for d in root.iterdir() if d.is_dir()):
        for image in sorted(person.glob('*.jpg')):
            paths.append(image)
            names.append(person.name)
    return paths, names
