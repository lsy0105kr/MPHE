#!/usr/bin/env python3
"""Experiment 1 driver: cost of a 1-bit membership output against the score-disclosure baseline.

Runs the compiled compare_depth (build/compare_depth) under /usr/bin/time -v, one process per config with a
memory cap, and saves results.json after every run. Also times the shipped demo path (3 parties, N=2^14)
in the same session, and checks the 1-bit output against the plaintext decision on real cached scores.

Run on an otherwise idle machine: these are timed runs. Usage: run.py [--quick]
"""
import json
import os
import re
import resource
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BIN = HERE / 'build/compare_depth'
THETA = 0.293
MEM_CAP = 10 * 1024 ** 3   # address-space cap per run: an oversized config dies alone instead of taking WSL down
RSS_STOP_MB = 7000         # do not go to a larger k once a run peaks above this (WSL has 12 GB)
ENV = {**os.environ, 'OMP_NUM_THREADS': '2'}   # same as the demo worker and the testbench


def _cap():
    resource.setrlimit(resource.RLIMIT_AS, (MEM_CAP, MEM_CAP))


def theory(n, k):
    B = 1 << max(0, (n - 1).bit_length())   # next power of two >= n
    return B, (1 if k == 0 else 1 + 4 * k + B.bit_length() - 1)


def run_one(n, k, delta, scores_csv=None, timeout=1500, depth=None):
    cmd = ['/usr/bin/time', '-v', str(BIN), '--n', str(n), '--k', str(k), '--delta', str(delta), '--theta', str(THETA)]
    if depth:
        cmd += ['--depth', str(depth)]
    if scores_csv:
        cmd += ['--scores', str(scores_csv)]
    B, td = theory(n, k)
    obj = {'n': n, 'k': k, 'delta': delta, 'B': B, 'theory_depth': depth or td}
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, preexec_fn=_cap, env=ENV)
    except subprocess.TimeoutExpired:
        obj['infeasible'] = f'timeout > {timeout} s'
        return obj
    out = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else ''
    if out.startswith('{'):
        obj.update(json.loads(out))
    else:   # no JSON: the run hit the memory cap or crashed
        obj['infeasible'] = f'exit {p.returncode}, over the {MEM_CAP >> 30} GB memory cap'
    m = re.search(r'Maximum resident set size \(kbytes\): (\d+)', p.stderr)
    obj['peak_rss_mb'] = int(m.group(1)) / 1024 if m else None
    return obj


def demo_baseline(queries):
    """The shipped demo path: 3 parties, horizontal packing, 192 people, encrypted query, threshold decryption."""
    sys.path.insert(0, str(ROOT / 'scripts'))
    from cpp_worker import CppWorker
    enrolled = np.load(ROOT / 'local/testbench-lfw-buffalo_sc.npz', allow_pickle=False)['enrolled'].astype(np.float64)
    gal = np.arange(len(enrolled))[1::2][:192]
    rows = [dict(id=f'p{i:05d}', company=chr(65 + i % 3), values=enrolled[g].tolist()) for i, g in enumerate(gal)]
    worker = CppWorker(ROOT / 'build/mpckks_membership', 3, Path(tempfile.mkdtemp()) / 'w.log', timeout=3600,
                       packing='horizontal')
    try:
        t = time.perf_counter()
        worker.call('init', threshold=0.5, enrollments=rows)
        init_s = time.perf_counter() - t
        rng = np.random.default_rng(0)
        times = []
        for j in range(queries):
            q = rng.standard_normal(512)
            q /= np.linalg.norm(q)
            t = time.perf_counter()
            worker.call('query', query=dict(id=f'q{j}', values=q.tolist()), query_mode='cipher')
            times.append(time.perf_counter() - t)
    finally:
        worker.close()
    return dict(people=192, parties=3, packing='horizontal', ring_dim=16384, param_depth=3, queries=queries,
                init_s=init_s, query_s_median=float(np.median(times)), query_s_min=float(min(times)),
                query_s_max=float(max(times)))


def decision_csv(n, path, per):
    """Rows of n gallery scores from the cached CKKS matrix: `per` enrolled + `per` outsider queries."""
    ckks = np.load(ROOT / 'local/testbench-lfw-buffalo_sc-ckks.npy')
    test = np.arange(len(ckks))[1::2]
    gal = test[:n]
    queries = list(gal[:per]) + list(test[n:n + per])
    with open(path, 'w') as f:
        for q in queries:
            f.write(','.join(f'{v:.6f}' for v in ckks[gal, q]) + '\n')
    return len(queries)


def delta_band():
    """Fraction of gallery best-scores within delta of theta (n=192, enrolled and outsider queries)."""
    ckks = np.load(ROOT / 'local/testbench-lfw-buffalo_sc-ckks.npy')
    test = np.arange(len(ckks))[1::2]
    gal = test[:192]
    best = np.concatenate([ckks[np.ix_(gal, gal)].max(axis=0), ckks[np.ix_(gal, test[192:384])].max(axis=0)])
    return {d: float(np.mean(np.abs(best - THETA) < d)) for d in (0.01, 0.02, 0.05, 0.1)}


def main():
    quick = '--quick' in sys.argv
    out_path = HERE / ('results_quick.json' if quick else 'results.json')
    report = dict(theta=THETA, baseline=[], sweep=[], not_run=[],
                  machine='WSL2 (12 GB), Intel Core Ultra 7 155H, OMP_NUM_THREADS=2')
    start = time.perf_counter()

    def save():
        report['wall_s'] = time.perf_counter() - start
        out_path.write_text(json.dumps(report, indent=2))   # after every run: a restart loses one config at most

    def show(tag, r):
        if r.get('infeasible'):
            print(f"[exp1] {tag}: INFEASIBLE, {r['infeasible']} (rss {r.get('peak_rss_mb') or 0:.0f}MB)", flush=True)
        else:
            print(f"[exp1] {tag}: depth {r['theory_depth']} level {r.get('level_after_or')} N={r.get('ring_dim')} "
                  f"logQ={r.get('logQ')} key {r.get('key_ms', 0):.0f}ms query {r.get('query_ms', 0):.0f}ms "
                  f"rss {r.get('peak_rss_mb') or 0:.0f}MB", flush=True)

    # Baseline: scores disclosed. Same binary, single key: minimal depth 1 and the demo's parameter depth 3.
    for depth in (1, 3):
        r = run_one(192, 0, 50, depth=depth)
        report['baseline'].append(r)
        show(f'baseline n=192 depth={depth}', r)
        save()
    report['demo'] = demo_baseline(3 if quick else 10)
    print(f"[exp1] demo path: {report['demo']}", flush=True)
    save()

    plan = {16: [5]} if quick else {16: [5, 6, 7], 192: [5, 6, 7], 1024: [5, 6, 7]}
    for delta in ([50] if quick else [50, 40]):
        for n, ks in plan.items():
            for i, k in enumerate(ks):
                r = run_one(n, k, delta)
                report['sweep'].append(r)
                show(f'n={n} k={k} d={delta}', r)
                if r.get('infeasible') or (r.get('peak_rss_mb') or 0) > RSS_STOP_MB:
                    for k2 in ks[i + 1:]:   # a larger k needs more memory still: formula only
                        report['not_run'].append(dict(n=n, k=k2, delta=delta, theory_depth=theory(n, k2)[1]))
                    save()
                    break
                save()

    ok = [s for s in report['sweep'] if not s.get('infeasible') and s['delta'] == 50]
    pick = max(ok, key=lambda s: (s['n'] == 192, s['k'] == 6, -s['n'], -s['k']))   # prefer n=192, k=6
    csv = HERE / 'decision_scores.csv'
    n_rows = decision_csv(pick['n'], csv, per=2 if quick else 8)
    check = run_one(pick['n'], pick['k'], 50, scores_csv=csv, timeout=5400)
    csv.unlink(missing_ok=True)
    print(f"[exp1] decision check (n={pick['n']}, k={pick['k']}): {check.get('agree')}/{check.get('queries')} agree",
          flush=True)
    report.update(decision_check=check, decision_rows=n_rows, delta_band=delta_band())
    save()
    write_report(report)
    print('wrote', out_path)


def write_report(r):
    head = ['| n | k | delta | depth | level after ip / cmp / OR | ring dim | logQ | eval keys MB | key ms | query ms | peak MB |',
            '| ---: | ---: | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |']

    def row(s):
        if s.get('infeasible'):
            return f"| {s['n']} | {s['k']} | {s['delta']} | {s['theory_depth']} | {s['infeasible']} | | | | | | |"
        mb = (s.get('relin_key_bytes', 0) + s.get('rotation_key_bytes', 0)) / 2 ** 20
        return (f"| {s['n']} | {s['k']} | {s['delta']} | {s['theory_depth']} | "
                f"{s.get('level_after_ip')} / {s.get('level_after_cmp')} / {s.get('level_after_or')} | "
                f"{s.get('ring_dim')} | {s.get('logQ')} | {mb:.0f} | {s.get('key_ms', 0):.0f} | "
                f"{s.get('query_ms', 0):.0f} | {s.get('peak_rss_mb') or 0:.0f} |")

    d, c = r['demo'], r['decision_check']
    out = ['# Experiment 1: depth and parameters for a 1-bit membership output', '',
           f"Machine: {r['machine']}. Timings are single runs on an idle machine; peak memory from /usr/bin/time -v.", '',
           'The demo reveals n per-person scores. Returning one membership bit needs the comparison and the OR '
           'under encryption: inner product (1) + f3 applied k times per person (4k) + OR over people '
           '(ceil(log2 B), B = n rounded up to a power of two). Each degree-7 f3 EvalPoly drops 4 levels in '
           'OpenFHE 1.6.1, not the 3 of the theoretical count, so depth = 1 + 4k + ceil(log2 n). '
           'OpenFHE picks the ring dimension from the depth at 128-bit security.', '',
           '## Baseline: scores disclosed (k = 0, single key, same binary)', '',
           'First row is the minimal depth 1; second row uses the parameter depth 3 the demo is built with.', '',
           *head, *[row(s) for s in r['baseline']], '',
           f"Demo path, measured in the same session ({d['parties']} parties, {d['packing']} packing, {d['people']} "
           f"people, encrypted query, threshold decryption, N = {d['ring_dim']}, parameter depth {d['param_depth']}): "
           f"median {d['query_s_median']:.2f} s per query over {d['queries']} queries (min {d['query_s_min']:.2f}, "
           f"max {d['query_s_max']:.2f}), end to end through the worker; setup {d['init_s']:.1f} s.", '',
           '## 1-bit circuit (single key)', '',
           *head, *[row(s) for s in r['sweep']], '',
           *([f'Not run (the previous k already peaked above {RSS_STOP_MB} MB or failed), depth from the formula:', '',
              '| n | k | delta | depth |', '| ---: | ---: | ---: | ---: |',
              *[f"| {s['n']} | {s['k']} | {s['delta']} | {s['theory_depth']} |" for s in r['not_run']], '']
             if r['not_run'] else []),
           f"## Decision check (n={c['n']}, k={c['k']}, theta={THETA})", '',
           f"On {r['decision_rows']} real score rows (cached CKKS scores, half enrolled and half outsider queries), "
           f"the 1-bit output agreed with the plaintext decision max_i s_i >= theta in "
           f"{c.get('agree')}/{c.get('queries')} cases"
           + ('' if c.get('agree') == c.get('queries') else f" (closest disagreeing margin {c.get('worst_margin', 0):.3f})")
           + '.', '',
           '## Score margin to theta', '',
           '| delta | share of queries whose best score is within delta of theta |', '| ---: | ---: |',
           *[f"| {k} | {v * 100:.1f}% |" for k, v in r['delta_band'].items()], '',
           '## Notes', '',
           '- The 1-bit circuit is single key; the demo path is 3-party threshold decryption. Compare the 1-bit rows '
           'with the k = 0 rows for the circuit cost alone.',
           '- The inner product is simulated by one plaintext multiply and rescale; the packed inner product adds '
           'rotations but no depth beyond the 1 counted (horizontal packing adds a mask level).',
           '- Each run is capped at 10 GB of address space so that an oversized config fails alone.', '']
    (HERE / 'RESULTS.md').write_text('\n'.join(out))


if __name__ == '__main__':
    main()
