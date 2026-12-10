#!/usr/bin/env python3
"""Demo evaluation on real face embeddings: accuracy, CKKS error and latency.

Answers four questions:
  1. per dataset: genuine/impostor accuracy, CKKS error, and whether CKKS changes any threshold decision
  2. how accuracy and latency change with the number of enrolled people
  3. plaintext query vs encrypted query
  4. horizontal vs vertical packing by gallery size

A dataset is a folder with one sub-folder per person holding at least two photos (LFW layout). The first
photo is enrolled, the second is the query. Embeddings use the demo's face model and are cached under local/.
Writes RESULTS.md and latest.json next to this script.
"""
import argparse
import json
import os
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

PACKINGS = ('none', 'horizontal', 'vertical')
SWEEP = (0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.55, 0.60)


def load_embeddings(folder, name, model, wanted):
    """(names, enrolled[n,512], query[n,512]) for people with two usable photos; cached per dataset and model."""
    cache = ROOT / 'local' / f'testbench-{name}-{model}.npz'
    if cache.is_file():
        saved = np.load(cache, allow_pickle=False)
        if len(saved['names']) >= wanted or bool(saved['complete']):
            return list(saved['names']), saved['enrolled'], saved['query']
    people = [d for d in sorted(Path(folder).iterdir()) if d.is_dir()]
    embedder = datasets.Embedder(ROOT / 'local', model)
    names, enrolled, query, skipped, complete = [], [], [], 0, True
    for person in people:
        if len(names) >= wanted:
            complete = False
            break
        photos = sorted(p for p in person.iterdir() if p.suffix.lower() in ('.jpg', '.jpeg', '.png'))[:2]
        if len(photos) < 2:
            continue
        try:
            first, second = (embedder.embed(p.read_bytes())[0] for p in photos)
        except ValueError:  # not exactly one face in one of the photos
            skipped += 1
            continue
        names.append(person.name)
        enrolled.append(first)
        query.append(second)
        if len(names) % 100 == 0:
            print(f'[embed] {len(names)} people ({skipped} skipped)', flush=True)
    if len(names) < 20:
        raise SystemExit(f'{folder}: need at least 20 people with two single-face photos, found {len(names)}')
    np.savez(cache, names=np.array(names), enrolled=np.array(enrolled), query=np.array(query), complete=complete)
    return names, np.array(enrolled), np.array(query)


def rates(enrolled, query, size, threshold):
    """Gate decision on plaintext scores for a gallery of the first `size` people, over every available query."""
    best = (enrolled[:size] @ query.T).max(axis=0)
    inside, outside = best[:size], best[size:]
    return dict(enrolled_queries=int(inside.size), outsider_queries=int(outside.size),
                fnir=float(np.mean(inside < threshold)),
                fpir=float(np.mean(outside >= threshold)) if outside.size else None,
                min_margin=float(np.abs(best - threshold).min()))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--dataset', default='lfw', help='Name used in the report and cache file (default: lfw)')
    parser.add_argument('--dataset-dir', type=Path, default=ROOT / 'local/lfw/lfw',
                        help='Folder with one sub-folder per person (default: local/lfw/lfw)')
    parser.add_argument('--sizes', default='10,100,1000', help='Enrolled people (default: 10,100,1000)')
    parser.add_argument('--packings', default=','.join(PACKINGS))
    parser.add_argument('--queries', type=int, default=10, help='CKKS queries per configuration, half enrolled (default: 10)')
    parser.add_argument('--none-max', type=int, default=100, help='Largest gallery for the unpacked layout (default: 100)')
    parser.add_argument('--threshold', type=float, default=0.5, help='Gate threshold (default: 0.5, the demo default)')
    parser.add_argument('--parties', type=int, default=3)
    parser.add_argument('--model', default='buffalo_sc')
    parser.add_argument('--binary', type=Path, default=ROOT / 'build/mpckks_membership')
    parser.add_argument('--no-write', action='store_true', help='Print only; keep RESULTS.md and latest.json')
    args = parser.parse_args()
    sizes = sorted({int(s) for s in args.sizes.split(',')})
    packings = [p for p in args.packings.split(',') if p]
    if sizes[0] < 2 or args.queries < 2 or any(p not in PACKINGS for p in packings) or not -1 <= args.threshold <= 1:
        parser.error('need sizes >= 2, queries >= 2, packings from none/horizontal/vertical, threshold in [-1,1]')
    if not args.dataset_dir.is_dir():
        parser.error(f'{args.dataset_dir} not found. ' + (datasets.LFW_HINT if args.dataset == 'lfw' else ''))
    if not args.binary.is_file():
        parser.error(f'{args.binary} not found; build first (cmake --build build)')

    half = args.queries // 2
    names, enrolled, query = load_embeddings(args.dataset_dir, args.dataset, args.model, sizes[-1] + 100)
    people = len(names)
    dropped = [s for s in sizes if s + half > people]
    sizes = [s for s in sizes if s + half <= people]
    if dropped:
        print(f'[skip] gallery sizes {dropped}: only {people} usable people', flush=True)

    # 1. dataset accuracy on plaintext scores (1:1, every pair)
    scores = enrolled @ query.T
    genuine, impostor = np.diag(scores), scores[~np.eye(people, dtype=bool)]
    accuracy = dict(people=people, genuine_pairs=int(genuine.size), impostor_pairs=int(impostor.size),
                    genuine_mean=float(genuine.mean()), impostor_mean=float(impostor.mean()),
                    impostor_max=float(impostor.max()),
                    sweep=[dict(threshold=t, fnmr=float(np.mean(genuine < t)), fmr=float(np.mean(impostor >= t)),
                                false_matches=int(np.sum(impostor >= t))) for t in sorted({*SWEEP, args.threshold})])

    started = time.perf_counter()
    rows = []
    for packing in packings:
        modes = ('plain',) if packing == 'vertical' else ('plain', 'cipher')
        with tempfile.TemporaryDirectory() as tmp:
            worker = CppWorker(args.binary, args.parties, Path(tmp) / 'worker.log', timeout=3600, packing=packing)
            try:
                worker.call('init', threshold=args.threshold, enrollments=[])
                added = 0
                for size in sizes:
                    if packing == 'none' and size > args.none_max:
                        continue
                    worker.call('add_many', enrollments=[
                        dict(id=f'p{i:05d}', company=chr(65 + i % args.parties), values=enrolled[i].tolist())
                        for i in range(added, size)])
                    added = size
                    # Half the queries are enrolled people (other photo), half are people outside the gallery.
                    inside = np.linspace(0, size - 1, half).astype(int)
                    picks = [(int(i), True) for i in inside] + [(size + k, False) for k in range(args.queries - half)]
                    warm = worker.call('query', query=dict(id='warm', values=query[picks[0][0]].tolist()), query_mode='plain')
                    runs = {mode: [] for mode in modes}
                    for person, is_enrolled in picks:  # modes interleaved per query so drift hits both equally
                        for mode in modes:
                            reply = worker.call('query', query=dict(id=f'q{person}', values=query[person].tolist()),
                                                query_mode=mode)
                            reply['_enrolled'] = is_enrolled
                            runs[mode].append(reply)
                    for mode in modes:
                        rs = runs[mode]
                        core = [r['ckks_core_ms'] for r in rs]
                        rows.append(dict(
                            packing=packing, people=size, query_mode=mode, queries=len(rs),
                            result_ciphertexts=rs[0]['comparison']['result_ciphertexts'],
                            core_ms=statistics.median(core), core_min_ms=min(core), core_max_ms=max(core),
                            match_ms=statistics.median(r['match_ms'] for r in rs),
                            partial_decrypt_ms=statistics.median(r['partial_decrypt_ms'] for r in rs),
                            fusion_ms=statistics.median(r['fusion_ms'] for r in rs),
                            fp64_ms=statistics.median(r['fp64_ms'] for r in rs),
                            rebuild_ms=warm['packing_build_ms'],
                            max_abs_error=max(r['query']['max_abs_error'] for r in rs),
                            decision_mismatches=sum(r['query']['decision_mismatch'] for r in rs),
                            enrolled_denied=sum(r['_enrolled'] and not r['query']['ckks_allow'] for r in rs),
                            outsider_passed=sum(not r['_enrolled'] and r['query']['ckks_allow'] for r in rs),
                            **rates(enrolled, query, size, args.threshold)))
                        row = rows[-1]
                        print(f"{packing:10s} people={size:5d} {mode:6s} core {row['core_ms']:9.1f} ms  "
                              f"max error {row['max_abs_error']:.1e}  mismatches {row['decision_mismatches']}", flush=True)
            finally:
                worker.close()

    report = dict(date=time.strftime('%Y-%m-%d %H:%M'), dataset=args.dataset, model=args.model,
                  threshold=args.threshold, parties=args.parties, queries_per_configuration=args.queries,
                  environment=dict(cpus=os.cpu_count(), omp_num_threads=2, note='single process, sequential, no network'),
                  wall_s=time.perf_counter() - started, accuracy=accuracy, rows=rows)
    markdown = render(report)
    print('\n' + markdown)
    if not args.no_write:
        (HERE / 'latest.json').write_text(json.dumps(report, indent=2) + '\n')
        (HERE / 'RESULTS.md').write_text(markdown)
        print(f'Wrote {HERE / "RESULTS.md"} and {HERE / "latest.json"}')


def pct(value):
    return '—' if value is None else f'{100 * value:.2f}%'


def render(report):
    acc, rows, theta = report['accuracy'], report['rows'], report['threshold']
    cell = {(r['packing'], r['people'], r['query_mode']): r for r in rows}
    sizes = sorted({r['people'] for r in rows})
    out = [f"# Demo evaluation · {report['dataset']}", '',
           f"- Date: {report['date']}",
           f"- Dataset: {report['dataset']}, {acc['people']} people with two usable photos (first enrolled, second queried)",
           f"- Face model: {report['model']}. Gate threshold θ = {theta}",
           f"- {report['parties']} companies, people assigned round-robin. {report['queries_per_configuration']} CKKS queries "
           'per configuration, half enrolled and half not',
           f"- Machine: {report['environment']['cpus']} logical CPUs, worker limited to OMP_NUM_THREADS=2, single process, "
           'sequential, no network', '',
           '## 1. Dataset accuracy and CKKS error', '',
           f"1:1 comparison on plaintext scores: {acc['genuine_pairs']} genuine pairs (mean {acc['genuine_mean']:.3f}), "
           f"{acc['impostor_pairs']} impostor pairs (mean {acc['impostor_mean']:.3f}, max {acc['impostor_max']:.3f}).", '',
           '| θ | Same person rejected (FNMR) | Different person accepted (FMR) | False matches |',
           '| ---: | ---: | ---: | ---: |']
    for s in acc['sweep']:
        mark = ' ← gate' if s['threshold'] == theta else ''
        out.append(f"| {s['threshold']:.2f}{mark} | {pct(s['fnmr'])} | {100 * s['fmr']:.4f}% | {s['false_matches']} |")
    worst = max(rows, key=lambda r: r['max_abs_error'])
    margin = min(r['min_margin'] for r in rows)
    out += ['', f"CKKS error over all {sum(r['queries'] for r in rows)} encrypted queries: maximum "
            f"{worst['max_abs_error']:.2e} ({worst['packing']}, {worst['people']} people, {worst['query_mode']} query). "
            f"The closest plaintext best score to θ was {margin:.2e} away, {margin / worst['max_abs_error']:.1e} times the "
            f"largest error. Decisions changed by CKKS: {sum(r['decision_mismatches'] for r in rows)}.", '']

    out += ['## 2. Gallery size', '',
            'FNIR: an enrolled person is denied. FPIR: a person outside the gallery passes. Both are computed on '
            'plaintext scores over every available query; the CKKS columns come from the sampled encrypted queries.', '',
            '| People | Enrolled queries | Outsider queries | FNIR | FPIR | Min margin to θ | Max CKKS error | CKKS mismatches | '
            + ' | '.join(f'{p} ms' for p in PACKINGS) + ' |',
            '| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ' + ' | '.join('---:' for _ in PACKINGS) + ' |']
    for size in sizes:
        group = [r for r in rows if r['people'] == size]
        first = group[0]
        times = [f"{cell[(p, size, 'plain')]['core_ms']:.0f}" if (p, size, 'plain') in cell else '—' for p in PACKINGS]
        out.append(f"| {size} | {first['enrolled_queries']} | {first['outsider_queries']} | {pct(first['fnir'])} | "
                   f"{pct(first['fpir'])} | {first['min_margin']:.2e} | {max(r['max_abs_error'] for r in group):.2e} | "
                   f"{sum(r['decision_mismatches'] for r in group)} | " + ' | '.join(times) + ' |')
    out += ['', 'Latency columns are the median CKKS core time with a plaintext query.', '']

    out += ['## 3. Plaintext query vs encrypted query', '',
            '| Layout | People | plain q ms | Enc(q) ms | plain / cipher | Max error plain | Max error cipher | Mismatches |',
            '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for packing in PACKINGS:
        for size in sizes:
            p, c = cell.get((packing, size, 'plain')), cell.get((packing, size, 'cipher'))
            if p and c:
                out.append(f"| {packing} | {size} | {p['core_ms']:.0f} | {c['core_ms']:.0f} | {p['core_ms'] / c['core_ms']:.2f} | "
                           f"{p['max_abs_error']:.2e} | {c['max_abs_error']:.2e} | "
                           f"{p['decision_mismatches'] + c['decision_mismatches']} |")
    out += ['', 'The two paths are run back to back for each query.', '']

    out += ['## 4. Horizontal vs vertical packing', '',
            '| People | Layout | Result ciphertexts | Core ms (min–max) | Matching ms | Partial decrypt ms | Fusion ms | '
            'Rebuild ms | Max error |',
            '| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for size in sizes:
        for packing in ('horizontal', 'vertical'):
            r = cell.get((packing, size, 'plain'))
            if r:
                out.append(f"| {size} | {packing} | {r['result_ciphertexts']} | {r['core_ms']:.0f} "
                           f"({r['core_min_ms']:.0f}–{r['core_max_ms']:.0f}) | {r['match_ms']:.0f} | "
                           f"{r['partial_decrypt_ms']:.0f} | {r['fusion_ms']:.0f} | {r['rebuild_ms']:.0f} | {r['max_abs_error']:.2e} |")
    out += ['', 'Plaintext query. Rebuild is the encryption cost at the first query after the gallery changed; it is not '
            'part of the core time.', '',
            '## Notes', '',
            '- Core time covers query encode/encrypt, encrypted matching, all-party partial decryption, Fusion and the '
            'decision. Face detection and embedding are not included.',
            '- θ is not tuned on a separate set of people here; the sweep in section 1 uses the same people it reports on.',
            '- People whose photos do not contain exactly one detected face are left out, which favours cleaner images.',
            '- Latency depends on machine state. Compare layouts within one run rather than across runs.', '']
    return '\n'.join(out)


if __name__ == '__main__':
    main()
