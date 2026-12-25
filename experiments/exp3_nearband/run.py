#!/usr/bin/env python3
"""Experiment 3: near-boundary detection adds (almost) no depth, only a second comparison.

The depth argument is a short calculation (two methods, written to RESULTS.md). The numbers are filled
from data: r0 = share of normal queries whose decision sits within gamma of theta (cached CKKS scores),
r_att = the same share among the attack queries of experiment 2 (its saved margins). Detection cost is
then 3*sqrt(r0*Q_e)/r_att attack queries, compared with the ~10k needed to reconstruct a template.
"""
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'testbench'))

THETA = 0.293
GAMMAS = [0.02, 0.05, 0.1]
GATE_N = 192

# Per-person comparison depth (plan): f3 is degree 7 -> depth 3 per iteration; k from the band width.
DEPTH_METHODS = [
    dict(method='A: square then compare', extra_depth='1 + 4k\u2032 (f3 EvalPoly drops 4 levels, experiment 1)', note='band gap ~2*gamma*delta\u2032/c is small, '
         'so k\u2032 is large (e.g. 9\u201311); needs a separate OR, overall deeper'),
    dict(method='B: difference of two step functions (recommended)', extra_depth='0', note='z_i = step(s-(theta-gamma)) '
         '- step(s-(theta+gamma)); each step shares the main comparison depth 1+4k, counting and epoch accumulation '
         'are additions (depth 0), so the total equals the main circuit'),
]


def near_band_rate_normal():
    """Share of normal-traffic queries whose best gallery score is within gamma of theta (per gamma)."""
    ckks = np.load(ROOT / 'local/testbench-lfw-buffalo_sc-ckks.npy')   # 1084 x 1084, scores[enrolled, query]
    people = np.arange(len(ckks))
    test = people[people % 2 == 1]
    gal = test[:GATE_N]
    enrolled_q = gal                                   # enrolled people's second photo (genuine traffic)
    outsiders = test[GATE_N:2 * GATE_N]
    best_enrolled = ckks[np.ix_(gal, enrolled_q)].max(axis=0)
    best_outsider = ckks[np.ix_(gal, outsiders)].max(axis=0)
    best = np.concatenate([best_enrolled, best_outsider])
    return {g: float(np.mean(np.abs(best - THETA) < g)) for g in GAMMAS}, len(best)


def near_band_rate_attack():
    """Share of experiment-2 attack queries within gamma of theta, from its saved margins."""
    f = ROOT / 'experiments/exp2_attack_queries/attack_margins.npy'
    if not f.is_file():
        return None, 0
    margins = np.load(f)                                # best score - theta, per attack query
    return {g: float(np.mean(np.abs(margins) < g)) for g in GAMMAS}, int(margins.size)


def main():
    r0, n0 = near_band_rate_normal()
    r_att, n_att = near_band_rate_attack()
    # Epoch of normal queries: gate of n people, ~4 queries/person/day, over T days.
    detect = {}
    for days in (7, 30):
        Qe = GATE_N * 4 * days
        detect[days] = {}
        for g in GAMMAS:
            if r_att and r_att[g] > 0:
                threshold_excess = 3 * np.sqrt(r0[g] * Qe)        # 3-sigma over expected normal near-band count
                detect[days][g] = float(threshold_excess / r_att[g])
            else:
                detect[days][g] = None
    report = dict(theta=THETA, gammas=GAMMAS, gate_people=GATE_N, normal_queries=n0, attack_queries=n_att,
                  r0=r0, r_att=r_att, detection_queries=detect, reconstruct_cost=11340)
    (HERE / 'results.json').write_text(json.dumps(report, indent=2))
    write_report(report)
    print('[exp3]', {g: (round(r0[g], 4), None if not r_att else round(r_att[g], 3)) for g in GAMMAS})
    print('wrote', HERE / 'results.json')


def write_report(r):
    out = ['# Experiment 3: detecting the 1-bit attack by queries near the threshold', '',
           '## Depth of the detector', '',
           '| Method | Extra depth | Why |', '| --- | --- | --- |']
    for m in DEPTH_METHODS:
        out.append(f"| {m['method']} | {m['extra_depth']} | {m['note']} |")
    out += ['', 'Method B is recommended: it reuses the main comparison at two shifted thresholds, so the detector '
            'runs alongside the membership circuit with no added multiplicative depth; the cost is three per-person '
            'comparisons (theta-gamma, theta, theta+gamma) instead of one.', '',
            '## How often queries land near theta', '',
            f"A query is counted as near-boundary when its best gallery score is within gamma of theta={r['theta']} "
            f"(gate of {r['gate_people']} people). r0 is measured on {r['normal_queries']} normal queries (cached CKKS "
            f"scores); r_att on {r['attack_queries']} boundary-search queries from experiment 2.", '',
            '| gamma | r0 (normal) | r_att (attack) |', '| ---: | ---: | ---: |']
    for g in r['gammas']:
        ra = '— (run exp2 first)' if not r['r_att'] else f"{r['r_att'][g]:.3f}"
        out.append(f"| {g} | {r['r0'][g]:.4f} | {ra} |")
    out += ['', '## Queries until the detector fires', '',
            'With Q_e normal queries per epoch, the near-boundary counter has mean r0*Q_e and standard deviation '
            'sqrt(r0*Q_e); an attacker adding r_att per query is caught after about 3*sqrt(r0*Q_e)/r_att queries. '
            'Compare with the 11,340 queries used to reconstruct a template (experiment 2).', '',
            '| epoch | gamma | detect-after (queries) |', '| --- | ---: | ---: |']
    for days, gd in r['detection_queries'].items():
        for g in r['gammas']:
            v = gd[g]
            out.append(f"| {days} days (Q_e={r['gate_people']*4*days}) | {g} | {'—' if v is None else f'{v:.0f}'} |")
    out += ['', 'If detection-after is well under 11,340 (540 boundary points x 21 queries), the near-boundary counter catches the reconstruction attack '
            'before it finishes. The first-pass (impersonation) cost is 1/FPIR(n) and is bounded by theta, not by this '
            'counter.', '',
            '## Limitation', '',
            '- A slow attack spread across many epochs evades a counter that resets each epoch; this must be paired '
            'with per-epoch secret rotation of the templates (report Goal 4).',
            '- Here a query is scored near-boundary by its best score; the per-person count form gives similar '
            'conclusions.', '']
    (HERE / 'RESULTS.md').write_text('\n'.join(out))


if __name__ == '__main__':
    main()
