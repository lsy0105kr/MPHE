#!/usr/bin/env python3
"""Query latency: plaintext query vs encrypted query, by number of people enrolled in one company.

Uses the persistent C++ worker (same joint keys and the same encrypted gallery for both paths).
Embeddings are seeded synthetic unit vectors, so no face data is needed; CKKS cost does not
depend on the vector values. Writes RESULTS.md and latest.json next to this script.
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

MODES = ('cipher', 'plain')
LABEL = {'cipher': 'Enc(q) × Enc(x)', 'plain': 'plain q × Enc(x)'}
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
               core_min_ms=min(r['ckks_core_ms'] for r in runs),
               core_max_ms=max(r['ckks_core_ms'] for r in runs),
               max_abs_error=max(r['query']['max_abs_error'] for r in runs),
               best=runs[0]['query']['ckks_best'], allow=runs[0]['query']['ckks_allow'],
               agrees_with_fp64=all(r['passed'] for r in runs), repeats=repeats)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--sizes', default='1,10,100', help='People enrolled in company A (default: 1,10,100)')
    parser.add_argument('--parties', type=int, default=3, help='Companies holding key shares (default: 3)')
    parser.add_argument('--repeats', type=int, default=5, help='Queries per mode and size; median reported (default: 5)')
    parser.add_argument('--threshold', type=float, default=0.5)
    parser.add_argument('--seed', type=int, default=20261214)
    parser.add_argument('--binary', type=Path, default=ROOT / 'build/mpckks_membership')
    parser.add_argument('--no-write', action='store_true', help='Print only; keep RESULTS.md and latest.json')
    args = parser.parse_args()
    sizes = sorted({int(s) for s in args.sizes.split(',')})
    if not sizes or sizes[0] < 1 or args.parties < 2 or args.repeats < 1:
        parser.error('need sizes >= 1, parties >= 2, repeats >= 1')
    if not args.binary.is_file():
        parser.error(f'{args.binary} not found; build first (cmake --build build)')

    rng = random.Random(args.seed)
    people = [random_unit(rng) for _ in range(sizes[-1])]
    # Query: person 0 with noise (cosine about 0.8), so every gallery size contains one match.
    noise = random_unit(rng)
    query = dict(id='bench-query', values=unit([0.8 * a + 0.6 * b for a, b in zip(people[0], noise)]))

    with tempfile.TemporaryDirectory() as tmp:
        started = time.perf_counter()
        worker = CppWorker(args.binary, args.parties, Path(tmp) / 'worker.log', timeout=1800)
        try:
            worker.call('init', threshold=args.threshold, enrollments=[])
            key_setup_ms = worker.status['key_setup_ms']
            ckks = worker.status['ckks']
            results, enrolled = [], 0
            for size in sizes:
                encrypt_ms = 0.0
                while enrolled < size:
                    reply = worker.call('add', enrollment=dict(id=f'person-{enrolled:05d}', company='A',
                                                               values=people[enrolled]))
                    encrypt_ms += reply['enrollment_encrypt_ms']
                    enrolled += 1
                worker.call('query', query=query, query_mode='plain')  # warm-up, not recorded
                row = dict(people=size, added_enrollment_encrypt_ms=encrypt_ms)
                for mode in MODES:
                    row[mode] = measure(worker, query, mode, args.repeats)
                results.append(row)
                c, p = row['cipher'], row['plain']
                print(f"people={size:5d}  cipher {c['ckks_core_ms']:10.1f} ms   plain {p['ckks_core_ms']:10.1f} ms   "
                      f"plain/cipher {p['ckks_core_ms'] / c['ckks_core_ms']:.2f}", flush=True)
        finally:
            worker.close()
        wall_s = time.perf_counter() - started

    report = dict(
        date=time.strftime('%Y-%m-%d %H:%M'), parties=args.parties, repeats=args.repeats,
        threshold=args.threshold, seed=args.seed, ckks=ckks, key_setup_ms=key_setup_ms,
        environment=dict(machine=platform.machine(), system=platform.platform(), cpus=os.cpu_count(),
                         omp_num_threads=2, note='single process, sequential; no network'),
        total_wall_s=wall_s, results=results)
    markdown = render(report)
    print('\n' + markdown)
    if not args.no_write:
        (HERE / 'latest.json').write_text(json.dumps(report, indent=2) + '\n')
        (HERE / 'RESULTS.md').write_text(markdown)
        print(f'Wrote {HERE / "RESULTS.md"} and {HERE / "latest.json"}')


def render(report):
    r = report['results']
    lines = ['# Query latency results', '',
             f"- Date: {report['date']}",
             f"- Companies (key shares): {report['parties']}, all people enrolled in company A",
             f"- CKKS: ring dimension {report['ckks']['ring_dimension']}, depth {report['ckks']['multiplicative_depth']}, "
             f"scale {report['ckks']['configured_scale_bits']} bits, {report['ckks']['logical_slots']} slots, one ciphertext per person",
             f"- Median of {report['repeats']} queries per cell; joint key setup {report['key_setup_ms']:.0f} ms (not included below)",
             f"- Machine: {report['environment']['cpus']} logical CPUs, worker limited to OMP_NUM_THREADS=2, "
             'single process, sequential, no network',
             '- Core time = query encode/encrypt + matching + all-party partial decryption + Fusion + decision. '
             'Face extraction is excluded.', '',
             '## 1. Plaintext query vs encrypted query', '',
             '| People | Enc(q) × Enc(x) core ms | plain q × Enc(x) core ms | Saved ms | plain / cipher | FP64 µs |',
             '| ---: | ---: | ---: | ---: | ---: | ---: |']
    for row in r:
        c, p = row['cipher'], row['plain']
        lines.append(f"| {row['people']} | {c['ckks_core_ms']:.1f} | {p['ckks_core_ms']:.1f} | "
                     f"{c['ckks_core_ms'] - p['ckks_core_ms']:.1f} | {p['ckks_core_ms'] / c['ckks_core_ms']:.2f} | "
                     f"{p['fp64_ms'] * 1000:.2f} |")
    lines += ['', '## 2. Latency by number of people', '',
              '| People | Mode | Core ms | Per person ms | Query prep ms | Matching ms | Partial decrypt ms | Fusion ms |',
              '| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: |']
    for row in r:
        for mode in MODES:
            m = row[mode]
            lines.append(f"| {row['people']} | {LABEL[mode]} | {m['ckks_core_ms']:.1f} | "
                         f"{m['ckks_core_ms'] / row['people']:.1f} | {m['query_encrypt_ms']:.2f} | {m['match_ms']:.1f} | "
                         f"{m['partial_decrypt_ms']:.1f} | {m['fusion_ms']:.1f} |")
    lines += ['', '## 3. Correctness check', '',
              '| People | Mode | Best score | Decision | Max abs error vs FP64 | Agrees with FP64 |',
              '| ---: | --- | ---: | --- | ---: | --- |']
    for row in r:
        for mode in MODES:
            m = row[mode]
            lines.append(f"| {row['people']} | {LABEL[mode]} | {m['best']:.6f} | {'PASS' if m['allow'] else 'DENY'} | "
                         f"{m['max_abs_error']:.2e} | {'yes' if m['agrees_with_fp64'] else 'NO'} |")
    lines += ['', 'Query prep is encode + encrypt for the encrypted query and encode only for the plaintext query. '
              'These are local single-run medians, not throughput statistics.', '']
    return '\n'.join(lines)


if __name__ == '__main__':
    main()
