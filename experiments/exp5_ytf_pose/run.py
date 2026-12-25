#!/usr/bin/env python3
"""Experiment 5: how the genuine score and the 1:1 error rates change with pose and session (YouTube Faces).

Templates: E1 = most frontal frame of video A; E2 = the person's first LFW photo (ID photo enrolled, camera
queries). Queries are single frames: the rest of video A (same session) and video B (different session).
Impostor scores are the same query frames against the other people's templates of the same kind.
theta is fixed from LFW (the tables show 0.293 and 0.359; results.json also holds 0.231); nothing is tuned here.
"""
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import ytf_common as Y  # noqa: E402

YAW_BINS = [(0, 15), (15, 30), (30, 45), (45, 181)]
PITCH_BINS = [(0, 10), (10, 20), (20, 181)]


def label(lo, hi):
    return f'{lo}+' if hi > 90 else f'{lo}-{hi}'


def main():
    d = Y.load()
    people = d['people']
    results = dict(settings=d['settings'], pose_info=d['pose_info'], thetas=Y.THETAS, rows=[], pitch_rows=[],
                   variation=[])
    curves = {}
    for kind in ('E1', 'E2'):
        names, T = Y.template_matrix(d, kind, people)
        col = {p: j for j, p in enumerate(names)}
        for session, role in (('same', 'A'), ('different', 'B')):
            rows = np.concatenate([d['index'][p, role] for p in names])
            rows = rows[d['ok'][rows]]
            if kind == 'E1' and role == 'A':
                rows = rows[~np.isin(rows, list(d['e1_row'].values()))]   # the template frame is not a query
            S = d['emb'][rows] @ T.T
            own = np.array([col[p] for p in d['person'][rows]])
            gen = S[np.arange(len(rows)), own]
            mask = np.ones(S.shape, bool)
            mask[np.arange(len(rows)), own] = False
            yaw, pitch = d['yaw'][rows], d['pitch'][rows]
            for which, bins, angle, store in (('yaw', YAW_BINS, yaw, results['rows']),
                                              ('pitch', PITCH_BINS, pitch, results['pitch_rows'])):
                for lo, hi in bins + [(None, None)]:
                    sel = np.isfinite(angle) & (angle >= lo) & (angle < hi) if lo is not None else np.ones(len(rows), bool)
                    if not sel.any():
                        continue
                    g, imp = gen[sel], S[sel][mask[sel]]
                    store.append(dict(template=kind, session=session, bin=label(lo, hi) if lo is not None else 'all',
                                      frames=int(sel.sum()), people=int(len(set(d['person'][rows][sel]))),
                                      genuine_mean=float(g.mean()), genuine_p5=float(np.percentile(g, 5)),
                                      fnmr={str(t): Y.rate(g, t, True) for t in Y.THETAS},
                                      fmr={str(t): Y.rate(imp, t, False) for t in Y.THETAS}))
            # momentary variation: per video, std of the genuine score inside one yaw bin
            for lo, hi in YAW_BINS:
                stds = []
                for p in names:
                    sel = (d['person'][rows] == p) & np.isfinite(yaw) & (yaw >= lo) & (yaw < hi)
                    if sel.sum() >= 8:
                        stds.append(gen[sel].std())
                if stds:
                    results['variation'].append(dict(template=kind, session=session, bin=label(lo, hi),
                                                     videos=len(stds), std_mean=float(np.mean(stds)),
                                                     std_p90=float(np.percentile(stds, 90))))
            curves[kind, session] = (yaw, gen)
    (HERE / 'results.json').write_text(json.dumps(results, indent=1))
    figure(curves)
    report(results)
    print('wrote', HERE / 'results.json')


def figure(curves):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(7, 4.2))
    edges = np.arange(0, 65, 5)
    for (kind, session), color in zip(curves, ('#1f77b4', '#ff7f0e', '#2ca02c', '#d62728')):
        yaw, gen = curves[kind, session]
        mid, mean, lo, hi = [], [], [], []
        for a, b in zip(edges[:-1], edges[1:]):
            sel = np.isfinite(yaw) & (yaw >= a) & (yaw < b)
            if sel.sum() >= 50:
                mid.append((a + b) / 2); mean.append(gen[sel].mean())
                lo.append(np.percentile(gen[sel], 5)); hi.append(np.percentile(gen[sel], 95))
        ax.plot(mid, mean, 'o-', color=color, label=f'{kind}, {session} session')
        ax.fill_between(mid, lo, hi, color=color, alpha=0.12)
    for t in (0.293, 0.359):
        ax.axhline(t, color='gray', ls='--', lw=0.8)
        ax.text(61, t, f'theta={t}', fontsize=7, va='bottom', ha='right')
    ax.set_xlabel('|yaw| (degrees)'); ax.set_ylabel('genuine score (mean, 5-95% band)')
    ax.legend(fontsize=8); fig.tight_layout()
    (HERE / 'figures').mkdir(exist_ok=True)
    fig.savefig(HERE / 'figures/yaw_vs_genuine.png', dpi=130)
    plt.close(fig)


def table(rows, name):
    out = [f'| template | session | {name} | frames | people | genuine mean | genuine 5% | FNMR 0.293 | FNMR 0.359 | FMR 0.293 | FMR 0.359 |',
           '| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for r in rows:
        out.append(f"| {r['template']} | {r['session']} | {r['bin']} | {r['frames']} | {r['people']} | "
                   f"{r['genuine_mean']:.3f} | {r['genuine_p5']:.3f} | {Y.fmt(r['fnmr']['0.293'])} | "
                   f"{Y.fmt(r['fnmr']['0.359'])} | {Y.fmt(r['fmr']['0.293'])} | {Y.fmt(r['fmr']['0.359'])} |")
    return out


def report(r):
    s, p = r['settings'], r['pose_info']
    out = ['# Experiment 5: pose and session on YouTube Faces (single frame, 1:1)', '',
           f"Data: {s['chosen']} people (of {s['eligible']} with two usable videos, seed 0), videos A and B, middle 64 "
           f"frames each, buffalo_sc, det_size {s['det_size']}, border {s['border']}. theta from LFW, not tuned here.", '',
           'Templates: E1 = most frontal frame of video A; E2 = first LFW photo of the same person. '
           'Same session = other frames of video A; different session = video B. '
           'FMR = the same query frames against the other people\'s templates of the same kind.', '',
           '## By |yaw|', '', *table(r['rows'], 'abs yaw (deg)'), '',
           '## By |pitch|', '', *table(r['pitch_rows'], 'abs pitch (deg)'), '',
           '## Frame-to-frame variation inside one video and one yaw bin', '',
           'Standard deviation of the genuine score over the frames of a video that fall in the bin (videos with '
           'at least 8 such frames). This mixes expression, blur and lighting; YTF has no expression labels.', '',
           '| template | session | abs yaw (deg) | videos | mean std | 90% std |', '| --- | --- | --- | ---: | ---: | ---: |',
           *[f"| {v['template']} | {v['session']} | {v['bin']} | {v['videos']} | {v['std_mean']:.3f} | {v['std_p90']:.3f} |"
             for v in r['variation']], '',
           '![genuine score against yaw](figures/yaw_vs_genuine.png)', '',
           '## Limitations', '',
           '- YTF is low-quality YouTube video; expression cannot be separated from blur and lighting.',
           f"- Headpose rows were identified by correlation with landmark proxies (not from documentation): yaw = row "
           f"{p['yaw_row']} (|r| = {p['corr_yaw'][p['yaw_row']]:.2f}), roll = row {p['roll_row']} "
           f"(|r| = {p['corr_roll'][p['roll_row']]:.2f}), pitch = the remaining row {p['pitch_row']}. "
           f"Headpose columns were matched to frames by order, only for videos whose counts agree "
           f"({p['frames_with_pose'] * 100:.1f}% of frames); the rest are in the 'all' rows only. Treat pose bins as estimates.",
           '- Frames where the detector did not find exactly one face are excluded (see the embedding log for the count).', '']
    (HERE / 'RESULTS.md').write_text('\n'.join(out))


if __name__ == '__main__':
    main()
