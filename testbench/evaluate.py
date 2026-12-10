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


def encrypted_scores(args, enrolled, query):
    """Every query against every enrolled person through the CKKS pipeline: scores[i, j] = enrolled i vs query j.

    Uses the vertical layout because one query returns the scores of the whole gallery in one ciphertext.
    """
    people = len(enrolled)
    scores = np.empty((people, people))
    with tempfile.TemporaryDirectory() as tmp:
        worker = CppWorker(args.binary, args.parties, Path(tmp) / 'worker.log', timeout=3600, packing='vertical')
        try:
            worker.call('init', threshold=args.threshold, enrollments=[
                dict(id=f'p{i:05d}', company=chr(65 + i % args.parties), values=enrolled[i].tolist()) for i in range(people)])
            for j in range(people):
                reply = worker.call('query', query=dict(id=f'q{j}', values=query[j].tolist()), query_mode='plain')
                row = reply['query']['scores']  # ordered by template id, i.e. by enrolled index
                assert len(row) == people and row[0]['template'] == 'p00000'
                scores[:, j] = [s['ckks'] for s in row]
                if (j + 1) % 100 == 0:
                    print(f'[ckks] {j + 1}/{people} queries, every pair scored under encryption', flush=True)
        finally:
            worker.close()
    return scores


def pairs(matrix, mask):
    """(genuine scores, impostor scores) among the people selected by mask."""
    sub = matrix[np.ix_(mask, mask)]
    return np.diag(sub), sub[~np.eye(len(sub), dtype=bool)]


def threshold_study(scores, ckks, demo_threshold):
    """Pick θ on one half of the people by several rules, then count what passes on the other half."""
    people = len(scores)
    dev, test = np.arange(people) % 2 == 0, np.arange(people) % 2 == 1
    dev_genuine, dev_impostor = pairs(scores, dev)
    test_genuine, test_impostor = pairs(scores, test)
    grid = np.linspace(-0.2, 1.0, 2401)
    gap = [abs(np.mean(dev_genuine < t) - np.mean(dev_impostor >= t)) for t in grid]
    rules = [('Demo default', demo_threshold),
             ('Equal error rate on dev (FNMR = FMR)', float(grid[int(np.argmin(gap))]))]
    for target in (1e-2, 1e-3, 1e-4):
        if dev_impostor.size * target >= 3:  # enough dev impostor pairs to estimate this quantile
            rules.append((f'FMR = {100 * target:g}% on dev', float(np.quantile(dev_impostor, 1 - target, method='higher'))))
    rules.append(('Above every dev impostor score', float(np.nextafter(dev_impostor.max(), 2))))
    rules.append(('Above every dev impostor score + 0.05 margin', float(dev_impostor.max() + 0.05)))
    rows = []
    for rule, theta in rules:
        row = dict(rule=rule, threshold=theta,
                   genuine_passed=int(np.sum(test_genuine >= theta)), impostor_passed=int(np.sum(test_impostor >= theta)),
                   fnmr=float(np.mean(test_genuine < theta)), fmr=float(np.mean(test_impostor >= theta)))
        if ckks is not None:
            ckks_genuine, ckks_impostor = pairs(ckks, test)
            row.update(ckks_genuine_passed=int(np.sum(ckks_genuine >= theta)),
                       ckks_impostor_passed=int(np.sum(ckks_impostor >= theta)))
        rows.append(row)
    return dict(dev_people=int(dev.sum()), test_people=int(test.sum()), test_genuine_pairs=int(test_genuine.size),
                test_impostor_pairs=int(test_impostor.size), dev_impostor_pairs=int(dev_impostor.size), rows=rows)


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
    parser.add_argument('--skip-full-ckks', action='store_true',
                        help='Skip scoring every pair under CKKS for section 1 (about 1.3 s per person)')
    parser.add_argument('--fresh', action='store_true', help='Recompute the cached encrypted scores of section 1')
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
    ckks = None
    if not args.skip_full_ckks:
        # Same people, same pairs, same thresholds, but every score computed by the encrypted pipeline.
        # Scores do not depend on θ, so they are cached; --fresh recomputes them.
        saved = ROOT / 'local' / f'testbench-{args.dataset}-{args.model}-ckks.npy'
        if saved.is_file() and not args.fresh and np.load(saved).shape == scores.shape:
            ckks = np.load(saved)
            print(f'[ckks] reusing encrypted scores from {saved.name} (--fresh recomputes)', flush=True)
        else:
            ckks = encrypted_scores(args, enrolled, query)
            np.save(saved, ckks)
        ckks_genuine, ckks_impostor = np.diag(ckks), ckks[~np.eye(people, dtype=bool)]
        accuracy['ckks_max_abs_error'] = float(np.abs(ckks - scores).max())
        for row in accuracy['sweep']:
            t = row['threshold']
            row.update(ckks_fnmr=float(np.mean(ckks_genuine < t)), ckks_fmr=float(np.mean(ckks_impostor >= t)),
                       ckks_false_matches=int(np.sum(ckks_impostor >= t)),
                       decisions_changed=int(np.sum((ckks >= t) != (scores >= t))))
    accuracy['thresholds'] = threshold_study(scores, ckks, args.threshold)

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
           f"1:1 comparison with no encryption (FP64 dot products): {acc['genuine_pairs']} genuine pairs (mean {acc['genuine_mean']:.3f}), "
           f"{acc['impostor_pairs']} impostor pairs (mean {acc['impostor_mean']:.3f}, max {acc['impostor_max']:.3f}).", '',
           ]
    full = 'ckks_max_abs_error' in acc
    if full:
        out += [f"Every one of these {acc['genuine_pairs'] + acc['impostor_pairs']} pairs was also scored by the encrypted "
                f"pipeline: encrypted database, joint decryption, vertical layout. Largest difference from the unencrypted score: "
                f"{acc['ckks_max_abs_error']:.2e}.", '',
                '| θ | FNMR unencrypted | FNMR CKKS | FMR unencrypted | FMR CKKS | False matches unencrypted / CKKS | Decisions changed |',
                '| ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    else:
        out += ['| θ | Same person rejected (FNMR) | Different person accepted (FMR) | False matches |',
                '| ---: | ---: | ---: | ---: |']
    for s in acc['sweep']:
        mark = ' ← gate' if s['threshold'] == theta else ''
        if full:
            out.append(f"| {s['threshold']:.2f}{mark} | {pct(s['fnmr'])} | {pct(s['ckks_fnmr'])} | {100 * s['fmr']:.4f}% | "
                       f"{100 * s['ckks_fmr']:.4f}% | {s['false_matches']} / {s['ckks_false_matches']} | {s['decisions_changed']} |")
        else:
            out.append(f"| {s['threshold']:.2f}{mark} | {pct(s['fnmr'])} | {100 * s['fmr']:.4f}% | {s['false_matches']} |")
    if full:
        out += ['', 'FNMR: the same person scores below θ. FMR: a different person scores at or above θ. '
                '"Decisions changed" counts pairs whose unencrypted and CKKS scores fall on different sides of θ.']
    worst = max(rows, key=lambda r: r['max_abs_error'])
    margin = min(r['min_margin'] for r in rows)
    out += ['', f"Sections 2 to 4 sample {sum(r['queries'] for r in rows)} encrypted queries across layouts and query paths. Their largest CKKS error was "
            f"{worst['max_abs_error']:.2e} ({worst['packing']}, {worst['people']} people, {worst['query_mode']} query). "
            f"The closest plaintext best score to θ was {margin:.2e} away, {margin / worst['max_abs_error']:.1e} times the "
            f"largest error. Decisions changed by CKKS: {sum(r['decision_mismatches'] for r in rows)}.", '']

    gate = next(x for x in acc['sweep'] if x['threshold'] == theta)
    # No observed false match gives no FMR estimate; use the rule-of-3 upper bound (95%) instead.
    fmr_bound = gate['fmr'] if gate['false_matches'] else 3 / acc['impostor_pairs']
    out += ['## 2. Gallery size', '',
            'With N enrolled people the gate compares the best of N scores with θ, so its error rates follow from '
            'section 1: an outsider passes with probability FPIR = 1 − (1 − FMR)^N, and an enrolled person is denied '
            'with probability FNIR ≈ FNMR, independent of N. The table shows that prediction next to the rate counted '
            'on unencrypted best scores over every available query.', '',
            '| People | FNIR predicted | FNIR counted (queries) | FPIR predicted | FPIR counted (queries) | Min margin to θ | '
            'Max CKKS error | CKKS mismatches | ' + ' | '.join(f'{p} ms' for p in PACKINGS) + ' |',
            '| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ' + ' | '.join('---:' for _ in PACKINGS) + ' |']
    for size in sizes:
        group = [r for r in rows if r['people'] == size]
        first = group[0]
        predicted = 1 - (1 - fmr_bound) ** size
        times = [f"{cell[(p, size, 'plain')]['core_ms']:.0f}" if (p, size, 'plain') in cell else '—' for p in PACKINGS]
        out.append(f"| {size} | {pct(gate['fnmr'])} | {pct(first['fnir'])} ({first['enrolled_queries']}) | "
                   f"{'' if gate['false_matches'] else '< '}{100 * predicted:.3f}% | {pct(first['fpir'])} ({first['outsider_queries']}) | "
                   f"{first['min_margin']:.2e} | {max(r['max_abs_error'] for r in group):.2e} | "
                   f"{sum(r['decision_mismatches'] for r in group)} | " + ' | '.join(times) + ' |')
    out += ['', ('No impostor pair reached θ in section 1, so the predicted FPIR is an upper bound from the rule of 3 '
                 f"(FMR < 3 / {acc['impostor_pairs']}). " if not gate['false_matches'] else '')
            + 'Counted rates rest on the number of queries in parentheses; small counts are less reliable than the '
            'prediction. CKKS error, mismatches and latency are measured on the sampled encrypted queries; latency is '
            'the median CKKS core time with the query sent in the clear.', '']

    out += ['## 3. Query in the clear vs encrypted query', '',
            'Both columns use the encrypted database and joint decryption. They differ only in whether the Gate also '
            'encrypts its own camera embedding before matching. Section 1 is a different comparison: no encryption at '
            'all against the CKKS pipeline.', '',
            '| Layout | People | q in the clear ms | Enc(q) ms | clear / encrypted | Max error clear | Max error encrypted | Mismatches |',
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
    out += ['', 'Query sent in the clear. Rebuild is the encryption cost at the first query after the gallery changed; it is not '
            'part of the core time.', '',
            ]
    study = acc.get('thresholds')
    if study:
        has_ckks = 'ckks_genuine_passed' in study['rows'][0]
        out += ['## 5. Choosing the threshold', '',
                f"People are split in two halves. θ is chosen on the dev half ({study['dev_people']} people, "
                f"{study['dev_impostor_pairs']} impostor pairs) by each rule and then applied to the test half "
                f"({study['test_people']} people: {study['test_genuine_pairs']} genuine pairs, "
                f"{study['test_impostor_pairs']} impostor pairs).", '',
                '| Rule | θ | Same person passed | Different person passed | FNMR | FMR | '
                + ('Passed under CKKS (same / different) | ' if has_ckks else '') + 'Outsider passes gate of 1000 |',
                '| --- | ---: | ---: | ---: | ---: | ---: | ' + ('---: | ' if has_ckks else '') + '---: |']
        for r in study['rows']:
            bound = r['fmr'] if r['impostor_passed'] else 3 / study['test_impostor_pairs']
            out.append(f"| {r['rule']} | {r['threshold']:.3f} | {r['genuine_passed']} / {study['test_genuine_pairs']} | "
                       f"{r['impostor_passed']} / {study['test_impostor_pairs']} | {pct(r['fnmr'])} | {100 * r['fmr']:.4f}% | "
                       + (f"{r['ckks_genuine_passed']} / {r['ckks_impostor_passed']} | " if has_ckks else '')
                       + f"{'' if r['impostor_passed'] else '< '}{100 * (1 - (1 - bound) ** 1000):.1f}% |")
        out += ['', 'The last column applies FPIR = 1 − (1 − FMR)^1000 to the test FMR, with the rule-of-3 bound when no '
                'different person passed. Rules that need more dev impostor pairs than are available are left out.', '']
    out += ['## Notes', '',
            '- Core time covers query encode/encrypt, encrypted matching, all-party partial decryption, Fusion and the '
            'decision. Face detection and embedding are not included.',
            '- Sections 1 to 4 use every person and the gate threshold given on the command line. Section 5 is the only place where θ is chosen on one set of people and checked on another.',
            '- People whose photos do not contain exactly one detected face are left out, which favours cleaner images.',
            '- Latency depends on machine state. Compare layouts within one run rather than across runs.', '']
    return '\n'.join(out)


if __name__ == '__main__':
    main()
