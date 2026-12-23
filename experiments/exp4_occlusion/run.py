#!/usr/bin/env python3
"""Experiment 4: how much do hat / mask / sunglasses lower the genuine score, and FNMR at a fixed theta.

Real occluded faces (KoIn hard case) turned out to hold only two identities, so this experiment uses
controlled synthetic occlusion on LFW instead: each person's second photo gets a sunglasses / mask / hat
shape placed from its landmarks (experiments/occlude.py), is re-run through detect+align+recognize, and
scored against the clean first-photo template. The clean second photo is the baseline. A two-identity
KoIn check (synthetic vs real mask) is reported as a footnote when the KoIn data is present.

Decisions on plaintext scores (testbench: 0 cipher/plain mismatch); a sample is revalidated on the cipher path.
"""
import argparse
import contextlib
import io
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'experiments'))
import datasets  # noqa: E402
import occlude  # noqa: E402

THETAS = [0.231, 0.293, 0.359, 0.409, 0.500]
GATE_THETA = 0.293


def load_people():
    """LFW two-photo people: names, templates (photo1 embedding), clean query (photo2 embedding), photo2 path."""
    z = np.load(ROOT / 'local/testbench-lfw-buffalo_sc.npz', allow_pickle=False)
    names = [str(n) for n in z['names']]
    templates = z['enrolled'].astype(np.float64)
    clean = z['query'].astype(np.float64)
    paths = []
    for n in names:
        imgs = sorted((ROOT / 'local/lfw/lfw' / n).glob('*.jpg'))
        paths.append(imgs[1])        # second photo = query
    return names, templates, clean, paths


def embed_occluded(app, paths, kinds, sizes, limit=None):
    """For each person and (kind,size): occluded embedding (unit) and detected flag. Zero vector if FTA.

    Cached to local/exp4-occluded-buffalo_sc-<n>.npz so re-runs skip the (slow) re-embedding.
    """
    import cv2
    n = len(paths) if limit is None else min(limit, len(paths))
    cache = ROOT / f'local/exp4-occluded-buffalo_sc-{n}.npz'
    if cache.is_file():
        z = np.load(cache)
        if all(f'{k}_{s}_emb' in z for k in kinds for s in sizes):
            print(f'[exp4] reusing {cache.name}', flush=True)
            return ({(k, s): z[f'{k}_{s}_emb'] for k in kinds for s in sizes},
                    {(k, s): z[f'{k}_{s}_det'] for k in kinds for s in sizes}, n)
    out = {(k, s): np.zeros((n, 512)) for k in kinds for s in sizes}
    detected = {(k, s): np.zeros(n, dtype=bool) for k in kinds for s in sizes}
    start = time.perf_counter()
    for i in range(n):
        image = cv2.imread(str(paths[i]))
        kps = occlude.landmarks(app, image) if image is not None else None
        for k in kinds:
            for s in sizes:
                if kps is None:
                    continue
                faces = app.get(occlude.occlude(image, kps, k, s))
                if len(faces) != 1:        # occlusion broke detection -> FTA (rejected at the gate)
                    continue
                v = np.asarray(faces[0].embedding, dtype=np.float64)
                out[(k, s)][i] = v / np.linalg.norm(v)
                detected[(k, s)][i] = True
        if (i + 1) % 200 == 0:
            print(f'[exp4] {i + 1}/{n}  {(i + 1) / (time.perf_counter() - start):.1f} face/s', flush=True)
    flat = {}
    for k in kinds:
        for s in sizes:
            flat[f'{k}_{s}_emb'] = out[(k, s)]
            flat[f'{k}_{s}_det'] = detected[(k, s)]
    np.savez(cache, **flat)
    print(f'[exp4] cached occluded embeddings to {cache}', flush=True)
    return out, detected, n


def rates(genuine, impostor, theta):
    return dict(fnmr=float(np.mean(genuine < theta)), fnmr_n=int(genuine.size),
                fmr=float(np.mean(impostor >= theta)), fmr_n=int(impostor.size),
                false_matches=int(np.sum(impostor >= theta)))


def koin_validation(app):
    """Synthetic mask vs real mask on the two KoIn hard-case identities (0054, 0055), if present."""
    import cv2
    koin = ROOT / 'local/koin'
    hard = koin / 'hardcase'
    if not hard.is_dir():
        return None
    rows = []
    for pid in sorted(d.name for d in hard.iterdir() if d.is_dir()):
        normal = sorted((koin / 'test' / pid).glob('*.jpg'))
        realmask = sorted((hard / pid).glob('*.jpg'))
        if not normal or not realmask:
            continue

        def embed(path):
            img = cv2.imread(str(path))
            faces = app.get(img) if img is not None else []
            if len(faces) != 1:
                return None
            v = np.asarray(faces[0].embedding, dtype=np.float64)
            return v / np.linalg.norm(v)
        tmpl = embed(normal[0])
        if tmpl is None:
            continue
        # synthetic mask on a clean normal query (normal[1]); real masked queries from hardcase
        img = cv2.imread(str(normal[min(1, len(normal) - 1)]))
        kps = occlude.landmarks(app, img)
        syn = None
        if kps is not None:
            faces = app.get(occlude.occlude(img, kps, 'mask', 'normal'))
            if len(faces) == 1:
                syn = np.asarray(faces[0].embedding, dtype=np.float64)
                syn = syn / np.linalg.norm(syn)
        real_scores = [float(tmpl @ e) for e in (embed(p) for p in realmask) if e is not None]
        rows.append(dict(person=pid, synthetic_mask_score=None if syn is None else float(tmpl @ syn),
                         real_mask_scores_mean=float(np.mean(real_scores)) if real_scores else None,
                         real_mask_n=len(real_scores)))
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--limit', type=int, default=None, help='people (for a quick run)')
    parser.add_argument('--sizes', default='normal,large')
    parser.add_argument('--no-cipher', action='store_true')
    args = parser.parse_args()
    kinds = list(occlude.TYPES)
    sizes = args.sizes.split(',')

    names, templates, clean, paths = load_people()
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        app = datasets.Embedder(ROOT / 'local', 'buffalo_sc').app
    occ, detected, n = embed_occluded(app, paths, kinds, sizes, args.limit)
    templates, clean = templates[:n], clean[:n]

    # Baseline: clean second photo.
    base_gen = np.sum(clean * templates, axis=1)
    base_imp = (clean @ templates.T)[~np.eye(n, dtype=bool)]
    report = dict(people=n, thetas=THETAS, baseline=dict(
        genuine_mean=float(base_gen.mean()), genuine_p5=float(np.percentile(base_gen, 5)),
        rates={str(t): rates(base_gen, base_imp, t) for t in THETAS}))

    conditions = {}
    for k in kinds:
        for s in sizes:
            det = detected[(k, s)]
            emb = occ[(k, s)]
            # Detected faces only for score stats; FTA counted separately (= gate rejection).
            gen = np.sum(emb[det] * templates[det], axis=1)
            imp = (emb[det] @ templates.T)[~np.eye(n, dtype=bool)[det]]   # detected query vs other templates
            cond = dict(kind=k, size=s, detected=int(det.sum()), fta=int((~det).sum()),
                        fta_rate=float((~det).mean()),
                        genuine_mean=float(gen.mean()) if gen.size else None,
                        genuine_median=float(np.median(gen)) if gen.size else None,
                        genuine_p5=float(np.percentile(gen, 5)) if gen.size else None,
                        genuine_drop_mean=float(base_gen[det].mean() - gen.mean()) if gen.size else None,
                        # FNMR counts FTA as a non-match (rejected), so it is over all n, not just detected.
                        rates={str(t): dict(
                            fnmr_detected=float(np.mean(gen < t)) if gen.size else None,
                            fnmr_with_fta=float((np.sum(gen < t) + (~det).sum()) / n),
                            fmr=float(np.mean(imp >= t)) if imp.size else None, fmr_n=int(imp.size))
                            for t in THETAS})
            conditions[f'{k}_{s}'] = cond
            print(f"[exp4] {k}/{s}: FTA {cond['fta']}/{n}, genuine mean {cond['genuine_mean']}, "
                  f"FNMR@0.293(+FTA) {cond['rates']['0.293']['fnmr_with_fta']:.3f}", flush=True)
    report['conditions'] = conditions
    report['koin_validation'] = koin_validation(app)

    # Cipher recheck: a sample of occluded (mask/normal) queries through the worker.
    if not args.no_cipher:
        report['cipher_check'] = cipher_recheck(templates, occ[('mask', 'normal')], detected[('mask', 'normal')])

    (HERE / 'results.json').write_text(json.dumps(report, indent=2))
    write_report(report)
    make_figure(base_gen, occ, detected, templates)
    print('wrote', HERE / 'results.json')


def cipher_recheck(templates, occ_emb, det, sample=200):
    import tempfile
    from cpp_worker import CppWorker
    idx = np.where(det)[0][:sample]
    if len(idx) == 0:
        return None
    gal = min(192, len(templates))     # small gallery is enough to check cipher==plain; full 1084 is needlessly slow
    rows = [dict(id=f'p{i:05d}', company=chr(65 + i % 3), values=templates[i].tolist()) for i in range(gal)]
    idx = idx[idx < gal]
    if len(idx) == 0:
        idx = np.arange(min(sample, gal))
    worker = CppWorker(ROOT / 'build/mpckks_membership', 3, Path(tempfile.mkdtemp()) / 'w.log',
                       timeout=3600, packing='vertical')
    max_err, mism = 0.0, 0
    try:
        worker.call('init', threshold=GATE_THETA, enrollments=rows)
        for i in idx:
            r = worker.call('query', query=dict(id=f'q{i}', values=occ_emb[i].tolist()), query_mode='plain')
            max_err = max(max_err, r['query']['max_abs_error'])
            mism += int(r['query']['decision_mismatch'])
    finally:
        worker.close()
    return dict(sample=int(len(idx)), max_abs_error=float(max_err), decision_mismatches=int(mism))


def write_report(r):
    out = ['# Experiment 4 — synthetic occlusion on LFW', '',
           f"- {r['people']} LFW people with two photos. Template = first photo, query = second photo.",
           '- Occlusion (sunglasses / mask / hat) placed from landmarks, re-run through detect+align+recognize.',
           '- Baseline = clean second photo. Decisions on plaintext scores; a cipher sample revalidates them.', '',
           '## Genuine score and gate error by occlusion', '',
           '| Condition | Detected | FTA | Genuine mean | Genuine p5 | Drop vs clean | FNMR@0.293 (+FTA) | FMR@0.293 |',
           '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    b = r['baseline']
    out.append(f"| clean (baseline) | {r['people']} | 0 | {b['genuine_mean']:.3f} | {b['genuine_p5']:.3f} | — | "
               f"{b['rates']['0.293']['fnmr']*100:.1f}% | {b['rates']['0.293']['fmr']*100:.4f}% |")
    for name, c in r['conditions'].items():
        gm = '—' if c['genuine_mean'] is None else f"{c['genuine_mean']:.3f}"
        gp = '—' if c['genuine_p5'] is None else f"{c['genuine_p5']:.3f}"
        dr = '—' if c['genuine_drop_mean'] is None else f"{c['genuine_drop_mean']:.3f}"
        fm = c['rates']['0.293']['fmr']
        out.append(f"| {c['kind']} ({c['size']}) | {c['detected']} | {c['fta']} | {gm} | {gp} | {dr} | "
                   f"{c['rates']['0.293']['fnmr_with_fta']*100:.1f}% | {'—' if fm is None else f'{fm*100:.4f}%'} |")
    out += ['', 'FNMR counts a detection failure (FTA) as a rejection, since an undetected face does not pass the gate. '
            'FMR uses the detected occluded queries against other people. Genuine n equals the detected count.', '',
            '## FNMR across thresholds (detection-failure included)', '',
            '| Condition | ' + ' | '.join(f'θ={t}' for t in r['thetas']) + ' |',
            '| --- | ' + ' | '.join('---:' for _ in r['thetas']) + ' |']
    out.append('| clean | ' + ' | '.join(f"{b['rates'][str(t)]['fnmr']*100:.1f}%" for t in r['thetas']) + ' |')
    for name, c in r['conditions'].items():
        out.append(f"| {c['kind']} ({c['size']}) | " +
                   ' | '.join(f"{c['rates'][str(t)]['fnmr_with_fta']*100:.1f}%" for t in r['thetas']) + ' |')
    if r.get('koin_validation'):
        out += ['', '## KoIn footnote (synthetic vs real mask, 2 identities)', '',
                '| Person | Synthetic mask score | Real mask score (mean) | Real n |',
                '| --- | ---: | ---: | ---: |']
        for k in r['koin_validation']:
            out.append(f"| {k['person']} | {k['synthetic_mask_score']} | {k['real_mask_scores_mean']} | {k['real_mask_n']} |")
        out += ['', 'Two identities only; this is an illustration, not a statistic.']
    if r.get('cipher_check'):
        cc = r['cipher_check']
        out += ['', f"Cipher recheck ({cc['sample']} masked queries, vertical layout): max error "
                f"{cc['max_abs_error']:.2e}, decision mismatches {cc['decision_mismatches']}."]
    out += ['', '## Limitations', '',
            '- Synthetic solid-shape occlusion ("structure-aware block", as in OCFR-2022), not a photorealistic '
            'render such as MaskTheFace; it does not reproduce texture, shadow or fit variation.',
            '- LFW is skewed toward Western faces.',
            '- Occlusion is applied to the query only; the template is a clean frontal photo.', '']
    (HERE / 'RESULTS.md').write_text('\n'.join(out))


def make_figure(base_gen, occ, detected, templates):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(7, 4))
    bins = np.linspace(-0.1, 1.0, 45)
    ax.hist(base_gen, bins=bins, histtype='step', label='clean', linewidth=2)
    for k in occ:
        if k[1] != 'normal':
            continue
        det = detected[k]
        gen = np.sum(occ[k][det] * templates[det], axis=1)
        if gen.size:
            ax.hist(gen, bins=bins, histtype='step', label=f'{k[0]}', linewidth=1.5)
    ax.axvline(GATE_THETA, color='k', linestyle='--', linewidth=1, label=f'θ={GATE_THETA}')
    ax.set_xlabel('genuine score (query vs own template)')
    ax.set_ylabel('count')
    ax.legend()
    ax.set_title('LFW genuine scores: clean vs synthetic occlusion (normal size)')
    fig.tight_layout()
    fig.savefig(HERE / 'figures/genuine_scores.png', dpi=130)
    plt.close(fig)


if __name__ == '__main__':
    main()
