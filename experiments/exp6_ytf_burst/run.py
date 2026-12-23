#!/usr/bin/env python3
"""Experiment 6: does a 16-frame burst fix what experiment 5 showed for single frames (YouTube Faces).

Single = the first frame of the burst. Burst = mean embedding, mean score, and the best k-of-16 from
experiment 7 (chosen on the dev people). Every method gets its own theta at the same FMR on the dev people,
so that "a burst lowers the effective threshold" is not mistaken for "a burst helps". FNMR is on the test
people. Split by template (E1 same camera family, E2 LFW photo), stride and the first frame's yaw.
"""
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import ytf_common as Y  # noqa: E402

FMRS = [1e-3, 1e-4]


def evaluate(d, kind, stride, methods, yaw_filter=None):
    wins = Y.windows(d, stride)
    if yaw_filter:
        wins = [w for w in wins if np.isfinite(w['first_yaw']) and yaw_filter(w['first_yaw'])]
    data = {}
    for split in ('dev', 'test'):
        people = [p for p in d['people'] if d['split'][p] == split]
        names, T = Y.template_matrix(d, kind, people)
        w = [x for x in wins if x['person'] in set(names)]
        scores, _ = Y.rule_scores(d, w, T)
        data[split] = {m: Y.genuine_impostor(scores[m], w, names)[:2] for m in methods}
        data[split]['_n'] = len(w)
    out = {}
    for m in methods:
        (gen_d, imp_d), (gen_t, imp_t) = data['dev'][m], data['test'][m]
        row = dict(windows_dev=data['dev']['_n'], windows_test=data['test']['_n'], at_fmr={})
        for f in FMRS:
            theta = Y.theta_at_fmr(imp_d, f) if len(imp_d) else None
            row['at_fmr'][str(f)] = dict(theta=theta, test_fnmr=Y.rate(gen_t, theta, True))
        row['fixed'] = dict(test_fmr=Y.rate(imp_t, Y.GATE_THETA, False), test_fnmr=Y.rate(gen_t, Y.GATE_THETA, True))
        out[m] = row
    return out


def frame_correlation(d, stride):
    """Mean pairwise cosine between the frames of a burst: how much new information 16 frames carry."""
    vals = []
    for w in Y.windows(d, stride):
        Q = d['emb'][w['rows']]
        G = Q @ Q.T
        vals.append((G.sum() - len(Q)) / (len(Q) * (len(Q) - 1)))
    return dict(mean=float(np.mean(vals)), p5=float(np.percentile(vals, 5)), p95=float(np.percentile(vals, 95)))


def main():
    d = Y.load()
    best_k = json.loads((HERE.parent / 'exp7_ytf_rules/results.json').read_text())['best_k_dev']
    methods = ['single', 'mean_embedding', 'mean_score', f'k{best_k}']
    results = dict(settings=d['settings'], fmrs=FMRS, best_k=best_k, methods=methods, runs={}, yaw30={},
                   frame_cosine={f'stride{s}': frame_correlation(d, s) for s in (1, 4)})
    for kind in ('E1', 'E2'):
        for stride in (1, 4):
            key = f'{kind}_stride{stride}'
            results['runs'][key] = evaluate(d, kind, stride, methods)
            results['yaw30'][key] = dict(below=evaluate(d, kind, stride, methods, lambda y: y < 30),
                                         above=evaluate(d, kind, stride, methods, lambda y: y >= 30))
    (HERE / 'results.json').write_text(json.dumps(results, indent=1))
    report(results)
    print('wrote', HERE / 'results.json')


def table(runs, methods):
    out = ['| template | stride | method | bursts (test) | theta (FMR 1e-3) | test FNMR | theta (FMR 1e-4) | test FNMR | at theta 0.293: FMR | FNMR |',
           '| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    th = lambda x: 'n/a' if x['theta'] is None else f"{x['theta']:.3f}"  # noqa: E731
    for key, run in runs.items():
        kind, stride = key.split('_stride')
        for m in methods:
            v = run[m]
            a, b = v['at_fmr'][str(FMRS[0])], v['at_fmr'][str(FMRS[1])]
            out.append(f"| {kind} | {stride} | {m.replace('_', ' ')} | {v['windows_test']} | {th(a)} | {Y.fmt(a['test_fnmr'])} | "
                       f"{th(b)} | {Y.fmt(b['test_fnmr'])} | {Y.fmt(v['fixed']['test_fmr'])} | {Y.fmt(v['fixed']['test_fnmr'])} |")
    return out


def improvement(run, method, fmr):
    s, b = run['single']['at_fmr'][str(fmr)]['test_fnmr'], run[method]['at_fmr'][str(fmr)]['test_fnmr']
    if not s or not b or s['rate'] == 0:
        return 'n/a'
    return f"{(s['rate'] - b['rate']) / s['rate'] * 100:.0f}%"


def report(r):
    s, methods = r['settings'], r['methods']
    burst = methods[1:]
    out = ['# Experiment 6: single frame against a 16-frame burst (YouTube Faces, 1:1)', '',
           f"Data: the same {s['chosen']} people, videos and dev/test split as experiments 5 and 7. Templates: E1 = most "
           f"frontal frame of video A, E2 = first LFW photo. Bursts come from video B: stride 1 = four windows of 16 "
           f"consecutive frames (about 0.7 s at 24 fps), stride 4 = one window of 16 frames over 64 (about 2.5 s). "
           f"Single = first frame of the burst. k-of-16 uses k = {r['best_k']}, the best k on the dev people in experiment 7.", '',
           'Each method gets its own theta at the same FMR on the dev people (impostor = a burst against another '
           'person\'s template); FNMR is on the test people. The last two columns keep theta = 0.293 for every method.', '',
           '## All bursts', '', *table(r['runs'], methods), '',
           '## Relative FNMR reduction against single frame: (single - burst) / single', '',
           '| template | stride | method | at FMR 1e-3 | at FMR 1e-4 |', '| --- | ---: | --- | ---: | ---: |']
    for key, run in r['runs'].items():
        kind, stride = key.split('_stride')
        out += [f"| {kind} | {stride} | {m.replace('_', ' ')} | {improvement(run, m, FMRS[0])} | {improvement(run, m, FMRS[1])} |"
                for m in burst]
    out += ['', '## Bursts whose first frame has |yaw| >= 30', '',
            *table({k: v['above'] for k, v in r['yaw30'].items()}, methods), '',
            '## Bursts whose first frame has |yaw| < 30', '',
            *table({k: v['below'] for k, v in r['yaw30'].items()}, methods), '',
            '## How different are the frames of a burst', '',
            '| stride | mean pairwise cosine between frames | 5% | 95% |', '| ---: | ---: | ---: | ---: |',
            *[f"| {k[-1]} | {v['mean']:.3f} | {v['p5']:.3f} | {v['p95']:.3f} |" for k, v in r['frame_cosine'].items()], '',
            '## Limitations', '',
            '- The yaw split uses the estimated headpose (see experiment 5) and only bursts whose first frame has it; '
            'the thresholds in the yaw tables are recalibrated on the dev bursts of the same subset.',
            '- FMR 1e-4 has few dev impostor pairs above the threshold; "n/a" means too few to set a threshold.',
            '- The four stride-1 windows of a video are not independent samples.', '']
    (HERE / 'RESULTS.md').write_text('\n'.join(out))


if __name__ == '__main__':
    main()
