#!/usr/bin/env python3
"""Naive evaluation: one table of latency, FNMR, FMR and CKKS error for every packing layout and query path.

Enrolls the first N people of a face dataset, then queries each of them with their second photo in every
configuration. All N x N scores of a configuration come from the encrypted pipeline, so its FNMR and FMR are
measured under CKKS, next to an unencrypted FP64 row. Writes NAIVE.md and naive.json next to this script.
"""
import argparse
import json
import statistics
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from cpp_worker import CppWorker  # noqa: E402
import datasets  # noqa: E402
from evaluate import load_embeddings  # noqa: E402

PACKINGS = ('none', 'horizontal', 'vertical', 'diagonal')
MODES = (('cipher', 'encrypted'), ('plain', 'in the clear'))


def error_rates(scores, threshold):
    genuine, impostor = np.diag(scores), scores[~np.eye(len(scores), dtype=bool)]
    return float(np.mean(genuine < threshold)), float(np.mean(impostor >= threshold))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--people', type=int, default=50, help='Enrolled people, each also queried once (default: 50)')
    parser.add_argument('--threshold', type=float, default=0.5)
    parser.add_argument('--dataset', default='lfw')
    parser.add_argument('--dataset-dir', type=Path, default=ROOT / 'local/lfw/lfw')
    parser.add_argument('--parties', type=int, default=3)
    parser.add_argument('--model', default='buffalo_sc')
    parser.add_argument('--binary', type=Path, default=ROOT / 'build/mpckks_membership')
    parser.add_argument('--no-write', action='store_true')
    args = parser.parse_args()
    if args.people < 2 or not -1 <= args.threshold <= 1:
        parser.error('need people >= 2 and threshold in [-1, 1]')
    if not args.dataset_dir.is_dir():
        parser.error(f'{args.dataset_dir} not found. ' + (datasets.LFW_HINT if args.dataset == 'lfw' else ''))

    names, enrolled, query = load_embeddings(args.dataset_dir, args.dataset, args.model, args.people)
    if len(names) < args.people:
        parser.error(f'only {len(names)} usable people in {args.dataset_dir}')
    n = args.people
    enrolled, query = enrolled[:n], query[:n]
    reference = enrolled @ query.T  # unencrypted scores: enrolled i vs query j
    fnmr, fmr = error_rates(reference, args.threshold)
    rows = [dict(packing='(no encryption)', query='—', supported=True, latency_ms=None, fnmr=fnmr, fmr=fmr,
                 max_abs_error=0.0, decisions_changed=0, result_ciphertexts=0)]
    fp64 = []  # the worker times its own FP64 baseline (all dot products, max, decision) on every query

    for packing in PACKINGS:
        with tempfile.TemporaryDirectory() as tmp:
            worker = CppWorker(args.binary, args.parties, Path(tmp) / 'worker.log', timeout=3600, packing=packing)
            try:
                worker.call('init', threshold=args.threshold, enrollments=[
                    dict(id=f'p{i:05d}', company=chr(65 + i % args.parties), values=enrolled[i].tolist()) for i in range(n)])
                modes = [m for m in MODES if not (packing == 'vertical' and m[0] == 'cipher')]
                scores = {mode: np.empty((n, n)) for mode, _ in modes}
                times = {mode: [] for mode, _ in modes}
                units = {}
                worker.call('query', query=dict(id='warm', values=query[0].tolist()), query_mode='plain')
                for j in range(n):  # query paths back to back, so machine drift affects both equally
                    for mode, _ in modes:
                        reply = worker.call('query', query=dict(id=f'q{j}', values=query[j].tolist()), query_mode=mode)
                        scores[mode][:, j] = [s['ckks'] for s in reply['query']['scores']]
                        times[mode].append(reply['ckks_core_ms'])
                        fp64.append(reply['fp64_ms'])
                        units[mode] = reply['comparison']['result_ciphertexts']
            finally:
                worker.close()
        for mode, label in MODES:
            if mode not in scores:
                rows.append(dict(packing=packing, query=label, supported=False))
                continue
            fnmr, fmr = error_rates(scores[mode], args.threshold)
            rows.append(dict(packing=packing, query=label, supported=True, latency_ms=statistics.median(times[mode]),
                             fnmr=fnmr, fmr=fmr, max_abs_error=float(np.abs(scores[mode] - reference).max()),
                             decisions_changed=int(np.sum((scores[mode] >= args.threshold) != (reference >= args.threshold))),
                             result_ciphertexts=units[mode]))
            print(f"{packing:10s} {label:12s} {rows[-1]['latency_ms']:9.1f} ms  FNMR {100 * fnmr:.2f}%  FMR {100 * fmr:.4f}%  "
                  f"max error {rows[-1]['max_abs_error']:.1e}", flush=True)

    rows[0]['latency_ms'] = statistics.median(fp64)
    report = dict(date=time.strftime('%Y-%m-%d %H:%M'), dataset=args.dataset, model=args.model, people=n,
                  threshold=args.threshold, parties=args.parties, genuine_pairs=n, impostor_pairs=n * (n - 1), rows=rows)
    markdown = render(report)
    print('\n' + markdown)
    if not args.no_write:
        (HERE / 'naive.json').write_text(json.dumps(report, indent=2) + '\n')
        (HERE / 'NAIVE.md').write_text(markdown)
        print(f'Wrote {HERE / "NAIVE.md"} and {HERE / "naive.json"}')


def render(report):
    out = [f"# Naive evaluation · {report['dataset']}", '',
           f"- Date: {report['date']}",
           f"- {report['people']} people enrolled across {report['parties']} companies; each is queried once with a second "
           f"photo ({report['genuine_pairs']} genuine pairs, {report['impostor_pairs']} impostor pairs)",
           f"- Face model {report['model']}, θ = {report['threshold']}",
           '- Latency is the median CKKS core time of one query against the whole gallery (single process, sequential, '
           'OMP_NUM_THREADS=2, no network, no face extraction)', '',
           '| Layout | Query | Latency ms | Result ciphertexts | FNMR | FMR | Max CKKS error | Decisions changed |',
           '| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |']
    for r in report['rows']:
        if not r['supported']:
            out.append(f"| {r['packing']} | {r['query']} | not supported | | | | | |")
            continue
        plain = r['packing'] == '(no encryption)'
        out.append(f"| {r['packing']} | {r['query']} | {format(r['latency_ms'], '.4f') if plain else format(r['latency_ms'], '.0f')} | "
                   f"{'—' if plain else r['result_ciphertexts']} | "
                   f"{100 * r['fnmr']:.2f}% | {100 * r['fmr']:.4f}% | {'—' if plain else format(r['max_abs_error'], '.2e')} | "
                   f"{'—' if plain else r['decisions_changed']} |")
    out += ['', 'FNMR: same person scores below θ. FMR: different person scores at or above θ. Every rate in an encrypted '
            'row is computed from scores produced by that configuration. "Decisions changed" counts pairs whose score '
            'falls on the other side of θ than the unencrypted score. The vertical layout has no encrypted-query circuit. '
            'The diagonal layout is the HyDia packing (PoPETs 2025): 512 diagonal ciphertexts, the query rotated 511 times, '
            'one score per slot; this implementation rotates by one slot repeatedly with a single joint rotation key.', '']
    return '\n'.join(out)


if __name__ == '__main__':
    main()
