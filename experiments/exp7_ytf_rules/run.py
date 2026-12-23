#!/usr/bin/env python3
"""Experiment 7: which rule should combine the 16 frames of a burst (YouTube Faces).

Rules on the frame scores s_1..s_m of a burst against one template: max (1-of-m), min (m-of-m), majority,
k-of-m for every k, mean score, mean embedding. Each rule gets its own theta at the same FMR on the dev
people; FNMR is then measured on the test people. Same bursts and split as experiment 6.
"""
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import ytf_common as Y  # noqa: E402

FMRS = [1e-3, 1e-4]
K2 = 6   # f3 iterations for the second comparison (count against k - 0.5, gap 1/32)
# extra depth per person in a 1-bit circuit (each f3 EvalPoly costs 4 levels, measured in experiment 1)
EXTRA_DEPTH = dict(mean_embedding=0, mean_score=0, max=4, min=4, majority=4 * K2, k=4 * K2, single=0)


def evaluate(d, kind, stride):
    """Per rule: theta at each FMR on dev, test FNMR there, and FMR/FNMR at the fixed gate theta."""
    wins = Y.windows(d, stride)
    out, norms_all = {}, None
    per_split = {}
    for split in ('dev', 'test'):
        people = [p for p in d['people'] if d['split'][p] == split]
        names, T = Y.template_matrix(d, kind, people)
        w = [x for x in wins if x['person'] in set(names)]
        scores, norms = Y.rule_scores(d, w, T)
        per_split[split] = (w, names, scores)
        norms_all = norms if norms_all is None else np.concatenate([norms_all, norms])
    for rule in per_split['dev'][2]:
        wd, nd, sd = per_split['dev']
        wt, nt, st = per_split['test']
        gen_d, imp_d, _ = Y.genuine_impostor(sd[rule], wd, nd)
        gen_t, imp_t, _ = Y.genuine_impostor(st[rule], wt, nt)
        row = dict(windows_dev=len(wd), windows_test=len(wt), impostor_dev=int(len(imp_d)), at_fmr={})
        for f in FMRS:
            theta = Y.theta_at_fmr(imp_d, f)
            row['at_fmr'][str(f)] = dict(theta=theta, dev_fnmr=Y.rate(gen_d, theta, True),
                                         test_fnmr=Y.rate(gen_t, theta, True), test_fmr=Y.rate(imp_t, theta, False))
        row['fixed'] = dict(theta=Y.GATE_THETA, test_fnmr=Y.rate(gen_t, Y.GATE_THETA, True),
                            test_fmr=Y.rate(imp_t, Y.GATE_THETA, False))
        out[rule] = row
    return out, per_split, norms_all


def gate(d, per_split, rules, thetas):
    """1:N on the test people: half enrolled, half outsiders. FNIR = enrolled burst not matched to its own
    template; FPIR = outsider burst matched to any enrolled template."""
    wt, names, st = per_split['test']
    n = min(192, len(names) // 2)
    enrolled = set(names[:n])
    cols = np.arange(n)
    own = {p: j for j, p in enumerate(names)}
    res = {}
    for rule in rules:
        theta = thetas[rule]
        if theta is None:
            res[rule] = None
            continue
        S = st[rule]
        miss = [S[i, own[w['person']]] < theta for i, w in enumerate(wt) if w['person'] in enrolled]
        alarm = [(S[i, cols] >= theta).any() for i, w in enumerate(wt) if w['person'] not in enrolled]
        res[rule] = dict(n=n, fnir=dict(rate=float(np.mean(miss)), count=int(np.sum(miss)), total=len(miss)),
                         fpir=dict(rate=float(np.mean(alarm)), count=int(np.sum(alarm)), total=len(alarm)))
    return res


def main():
    d = Y.load()
    results = dict(settings=d['settings'], fmrs=FMRS, m=Y.M, k2=K2, runs={})
    for kind in ('E1', 'E2'):
        for stride in (1, 4):
            rules, per_split, norms = evaluate(d, kind, stride)
            thetas = {r: v['at_fmr'][str(FMRS[0])]['theta'] for r, v in rules.items()}
            results['runs'][f'{kind}_stride{stride}'] = dict(
                rules=rules, gate=gate(d, per_split, list(rules), thetas),
                qbar_norm=dict(mean=float(norms.mean()), p5=float(np.percentile(norms, 5)),
                               p50=float(np.median(norms)), p95=float(np.percentile(norms, 95))))
    # best k on dev (not test) for experiment 6
    main_run = results['runs']['E1_stride1']['rules']
    key = str(FMRS[0])
    ks = [k for k in range(1, Y.M + 1) if main_run[f'k{k}']['at_fmr'][key]['dev_fnmr']]
    results['best_k_dev'] = min(ks, key=lambda k: main_run[f'k{k}']['at_fmr'][key]['dev_fnmr']['rate'])
    (HERE / 'results.json').write_text(json.dumps(results, indent=1))
    figure(results)
    report(results)
    print('wrote', HERE / 'results.json')


def figure(r):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    rules = r['runs']['E1_stride1']['rules']
    key = str(FMRS[0])
    get = lambda name: (rules[name]['at_fmr'][key]['test_fnmr'] or {}).get('rate')  # noqa: E731
    fig, ax = plt.subplots(figsize=(7, 4.2))
    ks = list(range(1, Y.M + 1))
    ax.plot(ks, [100 * get(f'k{k}') if get(f'k{k}') is not None else np.nan for k in ks], 'o-', label='k-of-16')
    for name, color in (('mean_score', '#d62728'), ('mean_embedding', '#2ca02c'), ('single', 'gray')):
        if get(name) is not None:
            ax.axhline(100 * get(name), color=color, ls='--', label=name.replace('_', ' '))
    ax.set_xlabel('k'); ax.set_ylabel(f'test FNMR (%) at FMR {FMRS[0]:g}')
    ax.set_xticks(ks); ax.legend(fontsize=8); fig.tight_layout()
    (HERE / 'figures').mkdir(exist_ok=True)
    fig.savefig(HERE / 'figures/k_sweep.png', dpi=130)
    plt.close(fig)


def depth_of(rule):
    if rule in ('k1', f'k{Y.M}'):   # same circuits as max and min
        return EXTRA_DEPTH['max']
    return EXTRA_DEPTH['k'] if rule.startswith('k') and rule[1:].isdigit() else EXTRA_DEPTH[rule]


def rule_table(run):
    out = ['| rule | theta (FMR 1e-3) | test FNMR | theta (FMR 1e-4) | test FNMR | at theta 0.293: FMR | FNMR | gate FNIR | gate FPIR | extra depth | scores shown to gate |',
           '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |']
    order = ['single', 'max', 'min', 'majority', 'mean_score', 'mean_embedding'] + [f'k{k}' for k in range(1, Y.M + 1)]
    for rule in order:
        v, g = run['rules'][rule], run['gate'][rule]
        a, b = v['at_fmr'][str(FMRS[0])], v['at_fmr'][str(FMRS[1])]
        th = lambda x: 'n/a' if x['theta'] is None else f"{x['theta']:.3f}"  # noqa: E731
        shown = 'n' if rule in ('mean_embedding', 'single') else '16n'
        out.append(f"| {rule.replace('_', ' ')} | {th(a)} | {Y.fmt(a['test_fnmr'])} | {th(b)} | {Y.fmt(b['test_fnmr'])} | "
                   f"{Y.fmt(v['fixed']['test_fmr'])} | {Y.fmt(v['fixed']['test_fnmr'])} | "
                   f"{Y.fmt(g['fnir']) if g else 'n/a'} | {Y.fmt(g['fpir']) if g else 'n/a'} | +{depth_of(rule)} | {shown} |")
    return out


def report(r):
    s = r['settings']
    main_run = r['runs']['E1_stride1']
    v = main_run['rules']['single']
    out = ['# Experiment 7: rules for combining a 16-frame burst (YouTube Faces)', '',
           f"Data: the same {s['chosen']} people, video B bursts and dev/test split as experiment 6. "
           f"Bursts: stride 1 = four windows of 16 consecutive frames per video; stride 4 = one window of 16 frames "
           f"spread over 64. Undetected frames are dropped; a burst needs at least 8 frames. "
           f"Main table: E1 template, stride 1 ({v['windows_dev']} dev and {v['windows_test']} test bursts, "
           f"{v['impostor_dev']} dev impostor pairs).", '',
           'Each rule gets its own theta at the same FMR on the dev people; FNMR is on the test people. '
           '"n/a" means the dev impostor set is too small for that FMR. k-of-16 with fewer than k detected frames '
           'counts as a rejection. Gate columns: test people, half enrolled (n in results.json), at the FMR 1e-3 '
           'theta; FNIR = enrolled burst not matched to its own template, FPIR = outsider burst matched to anyone.', '',
           '| rule | decision | as k-of-m |', '| --- | --- | --- |',
           '| max | max_f s_f >= theta | k = 1 (OR) |', '| min | min_f s_f >= theta | k = m (AND) |',
           '| majority | #{f : s_f >= theta} >= floor(m/2)+1 | k = 9 |',
           '| k-of-m | #{f : s_f >= theta} >= k | k = 1..16 |',
           '| mean score | (1/m) sum s_f >= theta | |',
           '| mean embedding | cos(normalize(sum q_f), x) >= theta | |', '',
           '## E1 template, stride 1', '', *rule_table(main_run), '',
           '![k sweep](figures/k_sweep.png)', '']
    for name, title in (('E1_stride4', 'E1 template, stride 4'), ('E2_stride1', 'E2 template (LFW photo), stride 1'),
                        ('E2_stride4', 'E2 template (LFW photo), stride 4')):
        out += [f'## {title}', '', *rule_table(r['runs'][name]), '']
    q = main_run['qbar_norm']
    out += ['## Mean score and mean embedding', '',
            'With qbar = (1/m) sum q_f: mean score = <qbar, x> = |qbar| cos(qbar, x). The two rules differ only by '
            f"|qbar| <= 1, which acts as a per-query change of theta. Measured |qbar| (stride 1): mean {q['mean']:.3f}, "
            f"5% {q['p5']:.3f}, median {q['p50']:.3f}, 95% {q['p95']:.3f}; stride 4: mean "
            f"{r['runs']['E1_stride4']['qbar_norm']['mean']:.3f}.", '',
            '## Cost in a 1-bit circuit', '',
            'Extra depth per person on top of 1 + 4k, before the OR over people (experiment 1: one f3 EvalPoly costs '
            '4 levels, so the paper-count 3k becomes 4k):', '',
            '- mean embedding: +0. The camera averages and normalizes the 16 frames in the clear and encrypts one query.',
            '- mean score: +0. The 16 frame scores are added with rotations; 1/m is folded into the comparison polynomial.',
            '- max, min: +4 = ceil(log2 16), an OR or AND over the frame bits.',
            f'- majority, k-of-m: +{4 * K2}. The count of frame bits is compared again with k - 0.5 (gap 1/32, k2 = {K2}).', '',
            'In the current design (scores decrypted, then decided), every rule except mean embedding shows the gate '
            '16n scores per burst instead of n.', '',
            f"Best k on the dev people (E1, stride 1, FMR 1e-3): k = {r['best_k_dev']}; experiment 6 uses it.", '',
            '## Limitations', '',
            '- FMR 1e-4 rests on few dev impostor pairs above the threshold; read those columns with their denominators.',
            '- Bursts of one video overlap in content (same clip), so the four stride-1 windows are not independent.', '']
    (HERE / 'RESULTS.md').write_text('\n'.join(out))


if __name__ == '__main__':
    main()
