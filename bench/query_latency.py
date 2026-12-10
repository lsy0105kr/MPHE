#!/usr/bin/env python3
"""Query latency by packing layout, query path (plaintext or encrypted) and people enrolled in one company.

Uses the persistent C++ worker with the same joint keys and encrypted gallery for both query paths.
Embeddings are seeded synthetic unit vectors, so no face data is needed; CKKS cost does not depend on
the vector values. Writes RESULTS.md and latest.json next to this script.
"""
import argparse
import json
import math
import os
import platform
import random
import statistics
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / 'scripts'))
from cpp_worker import CppWorker  # noqa: E402

PACKINGS = ('none', 'horizontal', 'vertical')
PACKING_LABEL = {'none': 'none', 'horizontal': 'horizontal', 'vertical': 'vertical'}
MODE_LABEL = {'cipher': 'Enc(q) × Enc(x)', 'plain': 'plain q × Enc(x)'}
STAGES = ('ckks_core_ms', 'query_encrypt_ms', 'match_ms', 'partial_decrypt_ms', 'fusion_ms')


def unit(values):
    norm = math.sqrt(sum(v * v for v in values))
    return [v / norm for v in values]


def random_unit(rng):
    return unit([rng.gauss(0, 1) for _ in range(512)])


def measure(worker, query, mode, repeats):
    runs = [worker.call('query', query=query, query_mode=mode) for _ in range(repeats)]
    row = {k: statistics.median(r[k] for r in runs) for k in STAGES}
    row.update(fp64_ms=statistics.median(r['fp64_ms'] for r in runs),
               result_ciphertexts=runs[0]['comparison']['result_ciphertexts'],
               max_abs_error=max(r['query']['max_abs_error'] for r in runs),
               best=runs[0]['query']['ckks_best'], allow=runs[0]['query']['ckks_allow'],
               agrees_with_fp64=all(r['passed'] for r in runs), repeats=repeats)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--sizes', default='1,10,100', help='People enrolled in company A (default: 1,10,100)')
    parser.add_argument('--packings', default=','.join(PACKINGS), help='Layouts to measure (default: none,horizontal,vertical)')
    parser.add_argument('--parties', type=int, default=3, help='Companies holding key shares (default: 3)')
    parser.add_argument('--repeats', type=int, default=5, help='Queries per cell; median reported (default: 5)')
    parser.add_argument('--threshold', type=float, default=0.5)
    parser.add_argument('--seed', type=int, default=20261214)
    parser.add_argument('--binary', type=Path, default=ROOT / 'build/mpckks_membership')
    parser.add_argument('--no-write', action='store_true', help='Print only; keep RESULTS.md and latest.json')
    args = parser.parse_args()
    sizes = sorted({int(s) for s in args.sizes.split(',')})
    packings = [p for p in args.packings.split(',') if p]
    if not sizes or sizes[0] < 1 or args.parties < 2 or args.repeats < 1 or any(p not in PACKINGS for p in packings):
        parser.error('need sizes >= 1, parties >= 2, repeats >= 1, packings from none/horizontal/vertical')
    if not args.binary.is_file():
        parser.error(f'{args.binary} not found; build first (cmake --build build)')

    rng = random.Random(args.seed)
    people = [random_unit(rng) for _ in range(sizes[-1])]
    # Query: person 0 with noise (cosine about 0.78), so every gallery size contains one match.
    noise = random_unit(rng)
    query = dict(id='bench-query', values=unit([0.8 * a + 0.6 * b for a, b in zip(people[0], noise)]))

    started = time.perf_counter()
    results, ckks, key_setup = [], {}, {}
    for packing in packings:
        modes = ('plain',) if packing == 'vertical' else ('cipher', 'plain')
        with tempfile.TemporaryDirectory() as tmp:
            worker = CppWorker(args.binary, args.parties, Path(tmp) / 'worker.log', timeout=1800, packing=packing)
            try:
                worker.call('init', threshold=args.threshold, enrollments=[])
                key_setup[packing] = worker.status['key_setup_ms']
                ckks[packing] = worker.status['ckks']
                enrolled = 0
                for size in sizes:
                    worker.call('add_many', enrollments=[dict(id=f'person-{i:05d}', company='A', values=people[i])
                                                         for i in range(enrolled, size)])
                    enrolled = size
                    warm = worker.call('query', query=query, query_mode='plain')  # warm-up; also triggers the packing rebuild
                    row = dict(packing=packing, people=size, build_ms=warm['packing_build_ms'])
                    for mode in modes:
                        row[mode] = measure(worker, query, mode, args.repeats)
                    results.append(row)
                    print(f"{packing:10s} people={size:5d}  " + '  '.join(
                        f"{mode} {row[mode]['ckks_core_ms']:9.1f} ms" for mode in modes), flush=True)
            finally:
                worker.close()

    report = dict(
        date=time.strftime('%Y-%m-%d %H:%M'), parties=args.parties, repeats=args.repeats,
        threshold=args.threshold, seed=args.seed, ckks=ckks, key_setup_ms=key_setup,
        environment=dict(machine=platform.machine(), system=platform.platform(), cpus=os.cpu_count(),
                         omp_num_threads=2, note='single process, sequential; no network'),
        total_wall_s=time.perf_counter() - started, results=results)
    markdown = render(report)
    print('\n' + markdown)
    if not args.no_write:
        (HERE / 'latest.json').write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')
        (HERE / 'RESULTS.md').write_text(markdown)
        print(f'Wrote {HERE / "RESULTS.md"} and {HERE / "latest.json"}')


def render(report):
    rows = report['results']
    sizes = sorted({r['people'] for r in rows})
    packings = [p for p in PACKINGS if any(r['packing'] == p for r in rows)]
    cell = {(r['packing'], r['people']): r for r in rows}
    first = report['ckks'][packings[0]]
    lines = ['# Query latency results', '',
             f"- Date: {report['date']}",
             f"- Companies (key shares): {report['parties']}, all people enrolled in company A",
             f"- CKKS: ring dimension {first['ring_dimension']}, depth {first['multiplicative_depth']}, scale {first['configured_scale_bits']} bits",
             f"- Median of {report['repeats']} queries per cell. Joint key setup (not included below): "
             + ', '.join(f"{p} {report['key_setup_ms'][p]:.0f} ms" for p in packings),
             f"- Machine: {report['environment']['cpus']} logical CPUs, worker limited to OMP_NUM_THREADS=2, "
             'single process, sequential, no network',
             '- Core time = query encode/encrypt + matching + all-party partial decryption + Fusion + decision. '
             'Face extraction is excluded.', '']

    lines += ['## 1. Packing layouts (plaintext query)', '',
              '| People | ' + ' | '.join(p + ' ms' for p in packings) + ' | Result ciphertexts (' + ' / '.join(packings) + ') |',
              '| ---: | ' + ' | '.join('---:' for _ in packings) + ' | --- |']
    for size in sizes:
        lines.append(f'| {size} | ' + ' | '.join(f"{cell[(p, size)]['plain']['ckks_core_ms']:.1f}" for p in packings)
                     + ' | ' + ' / '.join(str(cell[(p, size)]['plain']['result_ciphertexts']) for p in packings) + ' |')

    lines += ['', '## 2. Plaintext query vs encrypted query', '',
              '| Layout | People | Enc(q) × Enc(x) ms | plain q × Enc(x) ms | plain / cipher | FP64 µs |',
              '| --- | ---: | ---: | ---: | ---: | ---: |']
    for packing in packings:
        for size in sizes:
            r = cell[(packing, size)]
            if 'cipher' not in r:
                continue
            c, p = r['cipher'], r['plain']
            lines.append(f"| {packing} | {size} | {c['ckks_core_ms']:.1f} | {p['ckks_core_ms']:.1f} | "
                         f"{p['ckks_core_ms'] / c['ckks_core_ms']:.2f} | {p['fp64_ms'] * 1000:.2f} |")

    lines += ['', '## 3. Stage timings', '',
              '| Layout | People | Query path | Core ms | Per person ms | Query prep ms | Matching ms | Partial decrypt ms | Fusion ms | Packing rebuild ms |',
              '| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for r in rows:
        for mode in ('cipher', 'plain'):
            if mode not in r:
                continue
            m = r[mode]
            lines.append(f"| {r['packing']} | {r['people']} | {MODE_LABEL[mode]} | {m['ckks_core_ms']:.1f} | "
                         f"{m['ckks_core_ms'] / r['people']:.1f} | {m['query_encrypt_ms']:.2f} | {m['match_ms']:.1f} | "
                         f"{m['partial_decrypt_ms']:.1f} | {m['fusion_ms']:.1f} | {r['build_ms']:.0f} |")

    lines += ['', '## 4. Correctness check', '',
              '| Layout | People | Query path | Best score | Decision | Max abs error vs FP64 | Agrees with FP64 |',
              '| --- | ---: | --- | ---: | --- | ---: | --- |']
    for r in rows:
        for mode in ('cipher', 'plain'):
            if mode not in r:
                continue
            m = r[mode]
            lines.append(f"| {r['packing']} | {r['people']} | {MODE_LABEL[mode]} | {m['best']:.6f} | "
                         f"{'PASS' if m['allow'] else 'DENY'} | {m['max_abs_error']:.2e} | {'yes' if m['agrees_with_fp64'] else 'NO'} |")
    lines += ['', 'Query prep is encode + encrypt for the encrypted query and encode only for the plaintext query. '
              'Packing rebuild is the encryption cost paid at the first query after a gallery change and is not part '
              'of the core time. The vertical layout supports the plaintext query only. These are local single-run '
              'medians, not throughput statistics.', '']
    return '\n'.join(lines)


if __name__ == '__main__':
    main()
