#!/usr/bin/env python3
"""Testbench on real face embeddings. Produces two tables.

Table 1: every packing layout (none, horizontal, vertical, diagonal) with the query encrypted or in the
         clear, for several gallery sizes: query latency, result ciphertexts, cost of an enrollment change,
         and the largest CKKS error.
Table 2: threshold rules. Each rule picks θ on one half of the people; FMR, FNMR, FNIR and FPIR are then
         counted on the other half. All scores come from the encrypted pipeline.

A dataset is a folder with one sub-folder per person holding at least two photos (LFW layout). The first
photo is enrolled, the second is the query. Writes RESULTS.md and latest.json next to this script.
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

PACKINGS = ('none', 'horizontal', 'vertical', 'diagonal')
MODES = (('cipher', 'encrypted'), ('plain', 'plaintext'))
GATE_PEOPLE = 192  # enrolled people, and equally many outsiders, for FNIR/FPIR in table 2


def load_embeddings(folder, name, model, wanted=None):
    """(names, enrolled[n,512], query[n,512]) for people with two usable photos; cached per dataset and model."""
    cache = ROOT / 'local' / f'testbench-{name}-{model}.npz'
    if cache.is_file():
        saved = np.load(cache, allow_pickle=False)
        if bool(saved['complete']) or (wanted and len(saved['names']) >= wanted):
            return list(saved['names']), saved['enrolled'], saved['query']
    embedder = datasets.Embedder(ROOT / 'local', model)
    names, enrolled, query, skipped, complete = [], [], [], 0, True
    for person in sorted(d for d in Path(folder).iterdir() if d.is_dir()):
        if wanted and len(names) >= wanted:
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
    np.savez(cache, names=np.array(names), enrolled=np.array(enrolled), query=np.array(query), complete=complete)
    return names, np.array(enrolled), np.array(query)


def row_of(index, vectors, parties):
    return dict(id=f'p{index:05d}', company=chr(65 + index % parties), values=vectors[index].tolist())


def table_one(args, enrolled, query, sizes, packings):
    """Latency, result ciphertexts, enrollment-change cost and CKKS error for every configuration."""
    rows = []
    outsiders = [args.parties * sizes[-1] + k for k in range(args.queries - args.queries // 2)]
    extra = outsiders[-1] + 1  # the person added and removed to time an enrollment change
    for packing in packings:
        with tempfile.TemporaryDirectory() as tmp:
            worker = CppWorker(args.binary, args.parties, Path(tmp) / 'worker.log', timeout=3600, packing=packing)
            try:
                worker.call('init', threshold=args.threshold, enrollments=[])
                added = 0
                for size in sizes:
                    total = args.parties * size
                    worker.call('add_many', enrollments=[row_of(i, enrolled, args.parties) for i in range(added, total)])
                    added = total
                    inside = np.unique(np.linspace(0, total - 1, min(args.queries // 2, total)).astype(int))
                    picks = [int(i) for i in inside] + outsiders
                    worker.call('query', query=dict(id='warm', values=query[picks[0]].tolist()), query_mode='plain')
                    runs = {mode: [] for mode, _ in MODES}
                    for person in picks:  # query paths back to back, so machine drift affects both equally
                        for mode, _ in MODES:
                            runs[mode].append(worker.call(
                                'query', query=dict(id=f'q{person}', values=query[person].tolist()), query_mode=mode))
                    # Enrollment change: one more employee in company A, then the next query pays any re-encryption.
                    change = worker.call('add', enrollment=dict(id='extra', company='A', values=enrolled[extra].tolist()))
                    after = worker.call('query', query=dict(id='after', values=query[picks[0]].tolist()), query_mode='plain')
                    update_ms = change['enrollment_encrypt_ms'] + after['packing_build_ms']
                    worker.call('remove', id='extra')
                    for mode, label in MODES:
                        rs = runs[mode]
                        core = [r['ckks_core_ms'] for r in rs]
                        rows.append(dict(
                            packing=packing, query=label, per_company=size, people=total, queries=len(rs),
                            latency_ms=statistics.median(core), latency_min_ms=min(core), latency_max_ms=max(core),
                            result_ciphertexts=rs[0]['comparison']['result_ciphertexts'], update_ms=update_ms,
                            max_abs_error=max(r['query']['max_abs_error'] for r in rs),
                            decisions_changed=sum(r['query']['decision_mismatch'] for r in rs)))
                        print(f"{packing:10s} {label:12s} {size:3d}/company  {rows[-1]['latency_ms']:9.1f} ms  "
                              f"update {update_ms:8.1f} ms  max error {rows[-1]['max_abs_error']:.1e}", flush=True)
            finally:
                worker.close()
    return rows


def encrypted_scores(args, enrolled, query):
    """Every query against every enrolled person through the CKKS pipeline: scores[i, j] = enrolled i vs query j.

    Uses the vertical layout with a plaintext query, where one query returns the whole gallery's scores in
    one ciphertext. Other layouts give the same decisions (see the error column of table 1).
    """
    people = len(enrolled)
    saved = ROOT / 'local' / f'testbench-{args.dataset}-{args.model}-ckks.npy'
    if saved.is_file() and not args.fresh and np.load(saved).shape == (people, people):
        print(f'[ckks] reusing encrypted scores from {saved.name} (--fresh recomputes)', flush=True)
        return np.load(saved)
    scores = np.empty((people, people))
    with tempfile.TemporaryDirectory() as tmp:
        worker = CppWorker(args.binary, args.parties, Path(tmp) / 'worker.log', timeout=3600, packing='vertical')
        try:
            worker.call('init', threshold=args.threshold,
                        enrollments=[row_of(i, enrolled, args.parties) for i in range(people)])
            for j in range(people):
                reply = worker.call('query', query=dict(id=f'q{j}', values=query[j].tolist()), query_mode='plain')
                row = reply['query']['scores']  # ordered by template id, i.e. by enrolled index
                assert len(row) == people and row[0]['template'] == 'p00000'
                scores[:, j] = [s['ckks'] for s in row]
                if (j + 1) % 100 == 0:
                    print(f'[ckks] {j + 1}/{people} queries scored under encryption', flush=True)
        finally:
            worker.close()
    np.save(saved, scores)
    return scores


def pairs(matrix, members):
    """(genuine scores, impostor scores) among the given people."""
    sub = matrix[np.ix_(members, members)]
    return np.diag(sub), sub[~np.eye(len(sub), dtype=bool)]


def table_two(scores, demo_threshold, gate_people=GATE_PEOPLE):
    """Pick θ on the dev half by several rules; count the four error rates on the test half.

    FMR/FNMR use every test pair. FNIR/FPIR use a gate with `gate_people` enrolled test people, queried by
    those people's second photos (FNIR) and by equally many test people outside the gallery (FPIR).
    """
    people = np.arange(len(scores))
    dev, test = people[people % 2 == 0], people[people % 2 == 1]
    gate_people = min(gate_people, len(test) // 2)
    gallery, outsiders = test[:gate_people], test[gate_people:2 * gate_people]
    dev_genuine, dev_impostor = pairs(scores, dev)
    test_genuine, test_impostor = pairs(scores, test)
    best_enrolled = scores[np.ix_(gallery, gallery)].max(axis=0)   # best gallery score for each enrolled query
    best_outsider = scores[np.ix_(gallery, outsiders)].max(axis=0)
    grid = np.linspace(-0.2, 1.0, 2401)
    gap = [abs(np.mean(dev_genuine < t) - np.mean(dev_impostor >= t)) for t in grid]
    # (rule, θ, where the criterion is used). FVC names: FMR100 = FNMR at FMR 1%, FMR1000 at 0.1%, FMR10000 at 0.01%.
    rules = [('Demo default', float(demo_threshold), ''),
             ('Equal error rate on dev (FNMR = FMR)', float(grid[int(np.argmin(gap))]), 'FVC: EER')]
    sources = {1e-2: 'FVC: FMR100', 1e-3: 'FVC: FMR1000',
               1e-4: 'FVC: FMR10000; ArcFace on IJB-B and IJB-C (TAR at FAR = 1e-4)'}
    for target in (1e-2, 1e-3, 1e-4):
        if dev_impostor.size * target >= 3:  # enough dev impostor pairs to estimate this quantile
            rules.append((f'FMR = {100 * target:g}% on dev',
                          float(np.quantile(dev_impostor, 1 - target, method='higher')), sources[target]))
    rules.append(('Above every dev impostor score', float(np.nextafter(dev_impostor.max(), 2)), 'FVC: ZeroFMR'))
    rules.append(('Above every dev impostor score + 0.05', float(dev_impostor.max() + 0.05), ''))
    # 1:N balance point: unlike the other rules it is read off the gate queries themselves (middle of the tied range).
    gate_gap = np.array([abs(np.mean(best_enrolled < t) - np.mean(best_outsider >= t)) for t in grid])
    rules.append((f'FPIR = FNIR at the {gate_people}-person gate',
                  float(grid[gate_gap <= gate_gap.min() + 1e-12].mean()), '1:N balance point, chosen on the gate queries'))
    # Larger gates for the FPIR columns: test people first, then dev people; outsiders are whoever is left, up to n.
    order = np.concatenate([test, dev])
    larger = {n: scores[np.ix_(order[:n], order[n:2 * n])].max(axis=0)
              for n in (2 * gate_people, 4 * gate_people) if n < len(order)}
    rows = [dict(rule=rule, threshold=theta, source=source, highlight=rule.startswith('FMR = 0.01%'),
                 fmr=float(np.mean(test_impostor >= theta)), false_matches=int(np.sum(test_impostor >= theta)),
                 fnmr=float(np.mean(test_genuine < theta)), false_non_matches=int(np.sum(test_genuine < theta)),
                 fnir=float(np.mean(best_enrolled < theta)), enrolled_denied=int(np.sum(best_enrolled < theta)),
                 fpir=float(np.mean(best_outsider >= theta)), outsiders_passed=int(np.sum(best_outsider >= theta)),
                 fpir_larger={str(n): [int(np.sum(best >= theta)), int(best.size)] for n, best in larger.items()})
            for rule, theta, source in sorted(rules, key=lambda rule: rule[1])]
    return dict(dev_people=len(dev), test_people=len(test), dev_impostor_pairs=int(dev_impostor.size),
                test_genuine_pairs=int(test_genuine.size), test_impostor_pairs=int(test_impostor.size),
                gate_people=int(gate_people), rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--sizes', default='1,8,16,17,32,64', help='People per company in table 1 (default: 1,8,16,17,32,64)')
    parser.add_argument('--packings', default=','.join(PACKINGS))
    parser.add_argument('--queries', type=int, default=20, help='Queries per configuration, half enrolled (default: 20)')
    parser.add_argument('--threshold', type=float, default=0.5, help='Gate threshold; the "Demo default" rule (default: 0.5)')
    parser.add_argument('--dataset', default='lfw', help='Name used in the report and cache files (default: lfw)')
    parser.add_argument('--dataset-dir', type=Path, default=ROOT / 'local/lfw/lfw',
                        help='Folder with one sub-folder per person (default: local/lfw/lfw)')
    parser.add_argument('--parties', type=int, default=3)
    parser.add_argument('--model', default='buffalo_sc')
    parser.add_argument('--binary', type=Path, default=ROOT / 'build/mpckks_membership')
    parser.add_argument('--fresh', action='store_true', help='Recompute the cached encrypted scores used by table 2')
    parser.add_argument('--no-write', action='store_true', help='Print only; keep RESULTS.md and latest.json')
    parser.add_argument('--table2-only', action='store_true',
                        help='Recompute table 2 from the cached encrypted scores; keep table 1 of latest.json')
    args = parser.parse_args()
    sizes = sorted({int(s) for s in args.sizes.split(',')})
    packings = [p for p in args.packings.split(',') if p]
    if sizes[0] < 1 or args.queries < 2 or any(p not in PACKINGS for p in packings) or not -1 <= args.threshold <= 1:
        parser.error('need sizes >= 1, queries >= 2, packings from none/horizontal/vertical/diagonal, threshold in [-1,1]')
    if not args.dataset_dir.is_dir():
        parser.error(f'{args.dataset_dir} not found. ' + (datasets.LFW_HINT if args.dataset == 'lfw' else ''))
    if not args.binary.is_file():
        parser.error(f'{args.binary} not found; build first (cmake --build build)')

    names, enrolled, query = load_embeddings(args.dataset_dir, args.dataset, args.model)
    needed = args.parties * sizes[-1] + args.queries
    if len(names) < needed:
        parser.error(f'{len(names)} usable people; table 1 needs {needed} for these sizes')

    started = time.perf_counter()
    if args.table2_only:
        report = json.loads((HERE / 'latest.json').read_text())
        report['table2'] = table_two(encrypted_scores(args, enrolled, query), report['threshold'])
    else:
        report = dict(date=time.strftime('%Y-%m-%d %H:%M'), dataset=args.dataset, model=args.model, people=len(names),
                  threshold=args.threshold, parties=args.parties, queries_per_configuration=args.queries,
                  environment=dict(cpus=os.cpu_count(), omp_num_threads=2),
                  table1=table_one(args, enrolled, query, sizes, packings),
                  table2=table_two(encrypted_scores(args, enrolled, query), args.threshold))
        report['wall_s'] = time.perf_counter() - started
    markdown = render(report)
    print('\n' + markdown)
    if not args.no_write:
        (HERE / 'latest.json').write_text(json.dumps(report, indent=2) + '\n')
        results = HERE / 'RESULTS.md'   # the final-report experiments are appended below a marker: keep them
        _, mark, tail = results.read_text().partition('<!-- experiments:') if results.exists() else ('', '', '')
        results.write_text(markdown.rstrip('\n') + ('\n\n' + mark + tail if mark else '\n'))
        print(f'Wrote {HERE / "RESULTS.md"} and {HERE / "latest.json"}')


def ms(value):
    return f'{value:.0f}' if value >= 100 else f'{value:.1f}'


def table_two_lines(two):
    """Markdown of table 2. The row of the threshold the project settled on is in bold."""
    gate, larger = two['gate_people'], list(two['rows'][0]['fpir_larger'])
    out = ['| Rule | Used in | θ | FMR | FNMR | FNIR | FPIR | ' + ' | '.join(f'FPIR, {n} enrolled' for n in larger) + ' |',
           '| --- | --- | ---: | ---: | ---: | ---: | ---: | ' + ' | '.join('---:' for _ in larger) + ' |']
    for r in two['rows']:
        cells = [r['rule'], r['source'] or '—', f"{r['threshold']:.3f}",
                 f"{100 * r['fmr']:.4f}% ({r['false_matches']} / {two['test_impostor_pairs']})",
                 f"{100 * r['fnmr']:.2f}% ({r['false_non_matches']} / {two['test_genuine_pairs']})",
                 f"{100 * r['fnir']:.2f}% ({r['enrolled_denied']} / {gate})",
                 f"{100 * r['fpir']:.2f}% ({r['outsiders_passed']} / {gate})",
                 *[f"{100 * passed / total:.2f}% ({passed} / {total})" for passed, total in r['fpir_larger'].values()]]
        out.append('| ' + ' | '.join(f'**{c}**' if r['highlight'] else c for c in cells) + ' |')
    out += ['', 'Parentheses give the count over the number of trials. FMR: a different person scores at or above θ. '
            'FNMR: the same person scores below θ. FNIR: an enrolled person is denied by the gate. FPIR: a person outside '
            f"the gallery passes the gate. FNIR and the first FPIR column are for {gate} enrolled people. The last columns "
            'keep θ and enlarge the gate: test people first, then dev people, with the people left over as outsiders. '
            'Rules that need more dev impostor pairs than are available are left out.', '',
            'The row in bold is the threshold used for the encrypted comparison experiment: a standard 1:1 target that '
            f"also lets no outsider through the {gate}-person gate, close to that gate's own balance point. "
            'Used in: FVC = Fingerprint Verification Competition indicators (https://biolab.csr.unibo.it/FVCOnGoing); '
            'ArcFace = Deng et al., CVPR 2019 (https://arxiv.org/abs/1801.07698).']
    return out


def render(report):
    one, two = report['table1'], report['table2']
    sizes = sorted({r['per_company'] for r in one})
    cell = {(r['packing'], r['query'], r['per_company']): r for r in one}
    configs = [(p, q) for p in PACKINGS for _, q in MODES if any(k[:2] == (p, q) for k in cell)]
    worst = max(one, key=lambda r: r['max_abs_error'])
    out = [f"# Testbench results · {report['dataset']}", '',
           f"- Date: {report['date']}",
           f"- Dataset: {report['dataset']}, {report['people']} people with two usable photos (first enrolled, second queried). "
           f"Face model {report['model']}",
           f"- {report['parties']} companies holding key shares. Single process, sequential, OMP_NUM_THREADS=2, no network, "
           'no face extraction time',
           f"- Largest CKKS error in table 1: {worst['max_abs_error']:.2e}. Decisions that differ from the unencrypted "
           f"computation: {sum(r['decisions_changed'] for r in one)}", '',
           '## Table 1. Packing layout × query × gallery size', '',
           f"Each cell is measured on up to {report['queries_per_configuration']} queries: enrolled people's second photos and "
           'people outside the gallery, half each. The encrypted and the plaintext query run back to back for every query. '
           'One ciphertext holds 16 people, so the horizontal layout steps up at 17 people per company.', '',
           '### Query latency (median ms)', '',
           '| Layout | Query | ' + ' | '.join(f'{s}/company' for s in sizes) + ' |',
           '| --- | --- | ' + ' | '.join('---:' for _ in sizes) + ' |']
    for packing, label in configs:
        out.append(f'| {packing} | {label} | ' + ' | '.join(ms(cell[(packing, label, s)]['latency_ms']) for s in sizes) + ' |')
    out += ['', '### All measurements', '',
            '| Layout | Query | People per company | People | Latency ms (min–max) | Result ciphertexts | Enrollment change ms | '
            'Max CKKS error |',
            '| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |']
    for packing, label in configs:
        for s in sizes:
            r = cell[(packing, label, s)]
            out.append(f"| {packing} | {label} | {s} | {r['people']} | {ms(r['latency_ms'])} ({ms(r['latency_min_ms'])}–"
                       f"{ms(r['latency_max_ms'])}) | {r['result_ciphertexts']} | {ms(r['update_ms'])} | {r['max_abs_error']:.2e} |")
    out += ['', 'Latency is the CKKS core time of one query against the whole gallery: query encode/encrypt, encrypted '
            'matching, partial decryption by every company, Fusion and the decision. Enrollment change is the encryption '
            'time caused by adding one employee to company A. The horizontal layout re-encrypts only the block that changed; '
            'the vertical and diagonal layouts re-encrypt all 512 ciphertexts of every company. The vertical layout with an '
            'encrypted query needs 512 query ciphertexts, one per coordinate.', '',
            '## Table 2. Threshold rules', '',
            f"All scores are computed by the encrypted pipeline. People are split in two halves: θ is chosen on the dev half "
            f"({two['dev_people']} people, {two['dev_impostor_pairs']} impostor pairs) and applied to the test half "
            f"({two['test_people']} people). FMR and FNMR use every test pair ({two['test_genuine_pairs']} genuine, "
            f"{two['test_impostor_pairs']} impostor). FNIR and FPIR use a gate with {two['gate_people']} enrolled test people, "
            f"queried by those {two['gate_people']} people and by {two['gate_people']} other test people.", '',
            *table_two_lines(two), '',
            '## Notes', '',
            '- Latency depends on machine state. Compare configurations within one run.',
            '- People whose photos do not contain exactly one detected face are left out, which favours cleaner images.',
            '- Table 2 scores are computed with the vertical layout and a plaintext query, where one query returns the '
            'whole gallery. The other configurations differ from it by at most the CKKS error shown above.', '']
    return '\n'.join(out)


if __name__ == '__main__':
    main()
