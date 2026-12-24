#!/usr/bin/env python3
"""Experiment 1 driver: cost of a 1-bit membership output against the score-disclosure baseline.

theta and the CKKS parameters are fixed; the gallery size n varies. For each n, k is the smallest value whose gate
decisions equal the score-disclosure decisions (table 1, plaintext arithmetic on real scores); the cost of that
circuit is then measured against the score-disclosure circuit with build/compare_depth under /usr/bin/time -v (table 2).

Run on an otherwise idle machine: these are timed runs. Usage: run.py
"""
import json
import os
import re
import resource
import subprocess
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BIN = HERE / 'build/compare_depth'
THETA = 0.293              # FMR = 0.01% on the dev half (testbench table 2)
SIZES = (192, 384, 768)    # enrolled people; LFW has 1084 usable people, so 768 leaves 316 outsiders
MEM_CAP = 10 * 1024 ** 3   # address-space cap per run: an oversized config dies alone instead of taking WSL down
ENV = {**os.environ, 'OMP_NUM_THREADS': '2'}   # same as the demo worker and the testbench


def _cap():
    resource.setrlimit(resource.RLIMIT_AS, (MEM_CAP, MEM_CAP))


def run_one(n, k, rows):
    """One process: key generation, then one timed circuit evaluation per score row."""
    csv = HERE / 'scores.csv'
    np.savetxt(csv, rows, delimiter=',', fmt='%.6f')
    cmd = ['/usr/bin/time', '-v', str(BIN), '--n', str(n), '--k', str(k), '--delta', '50',
           '--theta', str(THETA), '--scores', str(csv)]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=3600, preexec_fn=_cap, env=ENV)
    csv.unlink()
    out = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else ''
    if not out.startswith('{'):   # no JSON: the run hit the memory cap or crashed
        raise SystemExit(f'n={n} k={k}: exit {p.returncode}, no result (memory cap {MEM_CAP >> 30} GB?)\n{p.stderr[-500:]}')
    obj = json.loads(out)
    obj['peak_rss_mb'] = int(re.search(r'Maximum resident set size \(kbytes\): (\d+)', p.stderr).group(1)) / 1024
    return obj


def gate_scores(n):
    """Real gate queries against n enrolled people (cached CKKS scores): the n enrolled, then up to n outsiders.
    People are taken from the test half first, then from the dev half."""
    ckks = np.load(ROOT / 'local/testbench-lfw-buffalo_sc-ckks.npy')
    order = np.r_[np.arange(len(ckks))[1::2], np.arange(len(ckks))[0::2]]
    gal = order[:n]
    return np.concatenate([ckks[np.ix_(gal, gal)], ckks[np.ix_(gal, order[n:2 * n])]], axis=1).T


def pick_queries(S, n, per=5):
    """Per group (enrolled, outsider): the `per` queries whose best score is closest to theta, and `per` random others."""
    rng, out = np.random.default_rng(0), []
    margin = np.abs(S.max(axis=1) - THETA)
    for group in (np.arange(n), np.arange(n, len(S))):
        order = group[np.argsort(margin[group])]
        out += [*order[:per], *rng.choice(order[per:], per, replace=False)]
    return np.array(out)


def one_bit_plain(S, k):
    """The circuit's arithmetic in plaintext: f3 applied k times to (s - theta)/2, then OR as a product."""
    x = (S - THETA) / 2
    for _ in range(k):
        x = (35 * x - 35 * x ** 3 + 21 * x ** 5 - 5 * x ** 7) / 16
    return 1 - np.prod((1 - x) / 2, axis=1)


def k_table(S, n):
    """Per k: gate decisions of the 1-bit arithmetic against the score-disclosure decision max s >= theta."""
    plain = S.max(axis=1) >= THETA
    rows = [dict(k=0, mismatch=0, fnir=float(np.mean(~plain[:n])), fpir=float(np.mean(plain[n:])))]
    for k in range(1, 9):
        bit = one_bit_plain(S, k) >= 0.5
        rows.append(dict(k=k, mismatch=int((bit != plain).sum()), fnir=float(np.mean(~bit[:n])),
                         fpir=float(np.mean(bit[n:]))))
    return rows


def main():
    out_path = HERE / 'results.json'
    report = dict(theta=THETA, sizes=[], machine='WSL2 (12 GB), Intel Core Ultra 7 155H, OMP_NUM_THREADS=2')
    start = time.perf_counter()
    for n in SIZES:
        S = gate_scores(n)
        table = k_table(S, n)
        k_star = next(row['k'] for row in table[1:] if row['mismatch'] == 0)   # StopIteration: no k up to 8 is enough
        idx = pick_queries(S, n)
        plain = S[idx].max(axis=1) >= THETA
        entry = dict(n=n, outsiders=len(S) - n, k_table=table, k=k_star, query_rows=idx.tolist(),
                     margin_min=float(np.abs(S[idx].max(axis=1) - THETA).min()))
        for name, k in (('scores', 0), ('one_bit', k_star)):
            r = run_one(n, k, S[idx])
            if k:
                r['agree'] = int(((np.array(r['bits']) >= 0.5) == plain).sum())
                r['max_abs_diff_plain'] = float(np.abs(np.array(r['bits']) - one_bit_plain(S[idx], k)).max())
            q = r['query_ms']
            print(f"[exp1] n={n} k={k}: level {r['level_after_or']} N={r['ring_dim']} logQ={r['logQ']} "
                  f"key {r['key_ms']:.0f}ms query median {np.median(q):.0f}ms ({min(q):.0f}-{max(q):.0f}) "
                  f"rss {r['peak_rss_mb']:.0f}MB agree {r.get('agree')}/{len(q)}", flush=True)
            entry[name] = r
        report['sizes'].append(entry)
        report['wall_s'] = time.perf_counter() - start
        out_path.write_text(json.dumps(report, indent=2))   # after every n: a restart loses one size at most
    write_report(report)
    print('wrote', out_path)


def write_report(r):
    def cost(label, n, s):
        mb = (s['relin_key_bytes'] + s['rotation_key_bytes']) / 2 ** 20
        q = np.array(s['query_ms']) / 1000
        return (f"| {n} | {label} | {s['k'] or '—'} | {s['level_after_ip']} / {s['level_after_cmp']} / "
                f"{s['level_after_or']} | {s['logQ']} | {s['ring_dim']} | {mb:.0f} | {s['key_ms'] / 1000:.2f} | "
                f"{np.median(q):.3f} ({q.min():.3f} to {q.max():.3f}) | {s['peak_rss_mb']:.0f} |")

    nq = len(r['sizes'][0]['scores']['query_ms'])
    out = ['# Experiment 1: cost of a 1-bit membership output against score disclosure', '',
           f"Machine: {r['machine']}, idle. Peak memory from /usr/bin/time -v.", '',
           f"Fixed: theta = {r['theta']} (FMR = 0.01% on the dev half), scaling modulus 2^50, 128-bit security, "
           '2 threads (as in the testbench). Independent variables: the output (the n scores, or one membership bit) '
           'and the number of enrolled people n.', '',
           '- Score disclosure: inner product under encryption, the n scores are decrypted and compared with theta in '
           'plaintext. Its decisions equal the unencrypted ones (testbench: max score error 5.7e-11, no decision differs).',
           '- 1 bit: b_i = (1 + f3^k((s_i - theta)/2))/2 per person, then OR as 1 - prod(1 - b_i), all under encryption. '
           'f3(x) = (35x - 35x^3 + 21x^5 - 5x^7)/16.', '',
           '## Table 1. Choosing k', '',
           'Equal accuracy means: the 1-bit decision equals the score-disclosure decision (max_i s_i >= theta) on every '
           'gate query (the n enrolled people and up to n outsiders; LFW, cached CKKS scores of the testbench), so FNIR '
           'and FPIR are equal too. For each n, k is the smallest number of f3 iterations that reaches it. The 1-bit '
           'arithmetic is evaluated in plaintext in this table. People come from the test half first, then the dev half.', '',
           '| n | outsider queries | FNIR | FPIR | decisions differing from score disclosure at k = 3 / 4 / 5 / 6 / 7 / 8 | chosen k |',
           '| ---: | ---: | ---: | ---: | --- | ---: |']
    for e in r['sizes']:
        t = e['k_table']
        out.append(f"| {e['n']} | {e['outsiders']} | {t[0]['fnir'] * 100:.2f}% | {t[0]['fpir'] * 100:.2f}% | "
                   + ' / '.join(str(x['mismatch']) for x in t[3:]) + f" | {e['k']} |")
    out += ['', 'FNIR and FPIR are those of score disclosure, and of the 1-bit output at the chosen k.', '',
            '## Table 2. Cost at equal accuracy', '',
            f'Each circuit: keys generated once, then {nq} real gate queries (10 enrolled, 10 outsiders; in each group '
            'the 5 whose best score is closest to theta and 5 random ones). Query time is the median (min to max).', '',
            'Level = levels the circuit consumed, read from the ciphertext after the inner product / comparison / OR; '
            'the parameter depth is set to exactly that. logQ and the ring dimension N follow from the level count, '
            'the scaling modulus and the security level. Key size, times and memory are measured.', '',
            '| n | output | k | level after ip / cmp / OR | logQ | N | eval keys MB | key gen s | query s | peak MB |',
            '| ---: | --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |']
    for e in r['sizes']:
        out += [cost('scores', e['n'], e['scores']), cost('1 bit', e['n'], e['one_bit'])]
    out += ['', '## Ciphertext decisions of the table 2 runs', '',
            '| n | k | queries | same decision as score disclosure | closest best score to theta | '
            'largest difference between ciphertext output and plaintext arithmetic |',
            '| ---: | ---: | ---: | ---: | ---: | ---: |',
            *[f"| {e['n']} | {e['k']} | {len(e['one_bit']['bits'])} | {e['one_bit']['agree']} | {e['margin_min']:.4f} | "
              f"{e['one_bit']['max_abs_diff_plain']:.1e} |" for e in r['sizes']],
            '', '## Notes', '',
            '- All rows of table 2 use the same single-key binary. The inner product is simulated by one plaintext '
            'multiply and rescale (1 level), so the times are those of the comparison and OR, not of a full query.',
            '- Each degree-7 f3 EvalPoly consumes 4 levels in OpenFHE 1.6.1 (3 in theory).',
            '- theta is fixed, so FPIR grows with n. From n = 384 the gate includes people of the dev half, on which '
            'theta was chosen.',
            '- Each run is capped at 10 GB of address space.', '']
    (HERE / 'RESULTS.md').write_text('\n'.join(out))


if __name__ == '__main__':
    main()
