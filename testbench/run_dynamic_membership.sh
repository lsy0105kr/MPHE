#!/usr/bin/env bash
# Run from an MPHE checkout, or pass --repo /path/to/MPHE.
set -euo pipefail
exec "${MPHE_PYTHON:-python3}" - "${BASH_SOURCE[0]}" "$@" <<'PYTHON'
import argparse
from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from time import perf_counter_ns


SIZES = (16, 17)
PEOPLE_PER_BLOCK = 16
THRESHOLD = 0.7


@dataclass(frozen=True)
class Phase:
    name: str
    roster: str
    enrolled: str
    epoch: int
    companies_encrypted: int


AB = Phase('AB', 'AB', 'AB', 1, 2)
ABC_EMPTY = Phase('ABC (C empty)', 'ABC', 'AB', 2, 2)
ABC = Phase('ABC', 'ABC', 'ABC', 2, 3)
AC = Phase('AC', 'AC', 'AC', 3, 3)
PHASES = (AB, ABC_EMPTY, ABC, AC)


def positive_int(value):
    value = int(value)
    if value < 1:
        raise argparse.ArgumentTypeError('must be a positive integer')
    return value


def find_repo(explicit, script):
    if explicit is not None:
        return explicit.expanduser().resolve()
    candidates = (Path.cwd(), *Path.cwd().parents, script.parent, *script.parent.parents)
    for candidate in candidates:
        if (candidate / 'scripts/cpp_worker.py').is_file():
            return candidate
    raise ValueError('MPHE checkout not found. Pass --repo /path/to/MPHE.')


def embeddings(size):
    # Dense, orthogonal unit vectors as used in the membership integration tests.
    scale = 512 ** -0.5
    people = {}
    for group, company in enumerate('ABC'):
        rows = []
        for index in range(size):
            axis = 64 * group + index
            values = [scale if (slot & axis).bit_count() % 2 == 0 else -scale for slot in range(512)]
            rows.append({'id': f'{company}-{index:02d}', 'company': company, 'values': values})
        people[company] = rows
    return people


def timed_call(worker, operation, **fields):
    start = perf_counter_ns()
    reply = worker.call(operation, **fields)
    return reply, elapsed_ms(start)


def elapsed_ms(start):
    return (perf_counter_ns() - start) / 1_000_000


def write_record(handle, row):
    handle.write(json.dumps(row, sort_keys=True, allow_nan=False) + '\n')
    handle.flush()


def git_commit(repo):
    try:
        result = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=repo,
                                capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.strip()


def cpu_model():
    try:
        for line in Path('/proc/cpuinfo').read_text(encoding='utf-8').splitlines():
            if line.startswith('model name'):
                return line.partition(':')[2].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


class Benchmark:
    def __init__(self, client, binary, output, measurements, verification, followups, timeout):
        self.client = client
        self.binary = binary
        self.output = output
        self.measurements = measurements
        self.verification = verification
        self.followups = followups
        self.timeout = timeout
        self.samples = []

    def record(self, case, phase, event, **fields):
        row = dict(case, phase=phase.name, event=event, **fields)
        write_record(self.measurements, row)
        self.samples.append(row)

    @contextmanager
    def start_worker(self, case, phase, people):
        log_name = f"n{case['per_company']}-r{case['trial']}-{case['mode']}-{phase.roster}.log"
        # Static AC uses the worker's default labels A/B for the logical companies A/C.
        # Preserve the original enrollment IDs and vectors across the two modes.
        rows = [row for company in phase.enrolled for row in people[company]]
        if case['mode'] == 'static' and phase == AC:
            rows = [dict(row, company='B') if row['company'] == 'C' else row for row in rows]

        start = perf_counter_ns()
        worker = self.client(self.binary, len(phase.roster), self.output / 'workers' / log_name,
                             timeout=self.timeout, packing='horizontal',
                             dynamic_companies=case['mode'] == 'dynamic')
        try:
            startup_ms = elapsed_ms(start)
            _, init_ms = timed_call(worker, 'init', threshold=THRESHOLD, enrollments=rows)
            self.record(case, phase, 'setup', startup_ms=startup_ms, init_ms=init_ms,
                        setup_ms=startup_ms + init_ms, worker_id=worker.status['worker_id'],
                        worker_pid=worker.process.pid, worker_log=f'workers/{log_name}')
            yield worker
        finally:
            worker.close()

    def change(self, worker, case, phase, op, **fields):
        before = worker.status['template_encrypt_count']
        reply, rpc_ms = timed_call(worker, op, **fields)
        status = reply['worker']
        after = status['template_encrypt_count']
        self.record(case, phase, 'change', operation=op, rpc_ms=rpc_ms,
                    key_setup_ms=status['key_setup_ms'] if op in ('join', 'leave') else None,
                    encrypt_count_before=before, encrypt_count_after=after,
                    membership_epoch=status.get('membership_epoch'),
                    response={key: reply[key] for key in ('joined', 'left', 'added', 'removed') if key in reply})
        if before != after:
            raise RuntimeError(f'{case} {op} changed the database encryption counter during the command')

    def measure(self, worker, case, phase, people, previous=None):
        dynamic = case['mode'] == 'dynamic'
        expected_ids = {row['id'] for company in phase.enrolled for row in people[company]}
        blocks_per_company = (case['per_company'] + PEOPLE_PER_BLOCK - 1) // PEOPLE_PER_BLOCK
        expected_blocks = len(phase.enrolled) * blocks_per_company
        expected_encrypted = (phase.companies_encrypted if dynamic else len(phase.enrolled)) * blocks_per_company
        worker_id, worker_pid = worker.status['worker_id'], worker.process.pid
        expected_allow = 'B' in phase.enrolled
        query = {'id': 'query-B-00', 'values': people['B'][0]['values']}

        for index in range(self.followups + 1):
            reply, rpc_ms = timed_call(worker, 'query', query=query, query_mode='plain')
            status = reply['worker']
            count = status['template_encrypt_count']
            scores = reply['query']['scores']
            observed_ids = {score['template'] for score in scores}
            result_blocks = reply['comparison']['result_ciphertexts']
            checks = dict(
                ckks_score_agreement=reply['passed'], query_mode=reply['query_mode'] == 'plain',
                decision=reply['query']['ckks_allow'] == expected_allow == reply['query']['fp64_allow'],
                result_ids=observed_ids == expected_ids and len(scores) == len(expected_ids),
                result_blocks=result_blocks == expected_blocks,
                score_switches=reply['score_switches'] == (expected_blocks if dynamic else 0),
                encrypt_count=count == expected_encrypted,
                worker_identity=status['worker_id'] == worker_id and worker.process.pid == worker_pid,
            )
            passed = all(checks.values())
            self.record(case, phase, 'query', sample=index, kind='first' if index == 0 else 'followup',
                        rpc_ms=rpc_ms, ckks_core_ms=reply['ckks_core_ms'],
                        packing_build_ms=reply['packing_build_ms'], worker_query_total_ms=reply['worker_query_total_ms'],
                        match_ms=reply['match_ms'], score_switch_ms=reply['score_switch_ms'],
                        partial_decrypt_ms=reply['partial_decrypt_ms'], fusion_ms=reply['fusion_ms'],
                        score_switches=reply['score_switches'], result_ciphertexts=result_blocks,
                        ckks_allow=reply['query']['ckks_allow'], expected_allow=expected_allow,
                        max_abs_error=reply['query']['max_abs_error'], encrypt_count=count,
                        expected_encrypt_count=expected_encrypted, worker_id=status['worker_id'],
                        worker_pid=worker.process.pid, checks=checks, passed=passed)
            if not passed:
                failed = ', '.join(name for name, ok in checks.items() if not ok)
                raise RuntimeError(f'{case} {phase.name} query {index} failed: {failed}. See measurements.jsonl.')

        # Keep fingerprint serialization and the extra C correctness query outside the timers.
        extra_checks = {}
        if phase == AC:
            probe = worker.call('query', query_mode='plain',
                                query={'id': 'query-C-00', 'values': people['C'][0]['values']})
            extra_checks['c_matches_after_b_is_removed'] = probe['passed'] and probe['query']['ckks_allow']

        checked = worker.call('status')
        status = checked['worker']
        fingerprints = checked['verified_fingerprints']
        key = status['public_key_fingerprint']
        epoch = status.get('membership_epoch')
        checks = dict(extra_checks, enrollment_ids=set(fingerprints) == expected_ids,
                      fingerprints_ready=all('#' in value for value in fingerprints.values()),
                      encrypt_count=status['template_encrypt_count'] == expected_encrypted,
                      stored_blocks=status['packing']['stored_ciphertexts'] == expected_blocks,
                      worker_identity=status['worker_id'] == worker_id and worker.process.pid == worker_pid,
                      company_count=status['parties'] == len(phase.roster))
        if dynamic:
            checks['roster'] = status['active_companies'] == list(phase.roster)
            checks['epoch'] = epoch == phase.epoch
        reused_ids = []
        if previous is not None:
            reused_ids = sorted(expected_ids.intersection(previous['fingerprints']))
            checks['survivor_fingerprints'] = all(fingerprints.get(identity) == previous['fingerprints'][identity]
                                                  for identity in reused_ids)
            checks['persistent_worker'] = worker_id == previous['worker_id'] and worker_pid == previous['worker_pid']
            checks['joint_key_for_epoch'] = (key == previous['joint_key_fingerprint']) == (epoch == previous['epoch'])

        snapshot = dict(case, phase=phase.name, roster=list(phase.roster), epoch=epoch,
                        worker_id=status['worker_id'], worker_pid=worker.process.pid,
                        active_companies=status.get('active_companies'), parties=status['parties'],
                        joint_key_fingerprint=key, encrypt_count=status['template_encrypt_count'],
                        expected_encrypt_count=expected_encrypted, fingerprints=fingerprints,
                        reused_enrollment_ids=reused_ids, expected_enrollment_ids=sorted(expected_ids),
                        stored_blocks=status['packing']['stored_ciphertexts'], ckks=status['ckks'],
                        checks=checks, passed=all(checks.values()))
        write_record(self.verification, snapshot)
        if not snapshot['passed']:
            failed = ', '.join(name for name, passed in checks.items() if not passed)
            raise RuntimeError(f'{case} {phase.name} verification failed: {failed}. See verification.jsonl.')
        return snapshot

    def run_dynamic(self, case, people):
        with self.start_worker(case, AB, people) as worker:
            ab = self.measure(worker, case, AB, people)
            self.change(worker, case, ABC_EMPTY, 'join', company='C')
            abc_empty = self.measure(worker, case, ABC_EMPTY, people, ab)
            self.change(worker, case, ABC, 'add_many', enrollments=people['C'])
            abc = self.measure(worker, case, ABC, people, abc_empty)
            self.change(worker, case, AC, 'leave', company='B')
            self.measure(worker, case, AC, people, abc)

    def run_static(self, case, people):
        with self.start_worker(case, AB, people) as worker:
            self.measure(worker, case, AB, people)
        with self.start_worker(case, ABC_EMPTY, people) as worker:
            abc_empty = self.measure(worker, case, ABC_EMPTY, people)
            self.change(worker, case, ABC, 'add_many', enrollments=people['C'])
            self.measure(worker, case, ABC, people, abc_empty)
        with self.start_worker(case, AC, people) as worker:
            self.measure(worker, case, AC, people)


def metric(rows, field, with_range=False):
    values = [row[field] for row in rows]
    center = f'{median(values):.2f}'
    if with_range:
        return f'{center} ({min(values):.2f}–{max(values):.2f})'
    return center


def write_report(path, samples, metadata):
    groups = defaultdict(list)
    for row in samples:
        groups[row['per_company'], row['phase'], row['mode'], row['event'], row.get('kind')].append(row)

    def select(size, phase, mode, event, kind=None):
        return groups[size, phase.name, mode, event, kind]

    lines = [
        '# Dynamic company membership benchmark', '',
        f"- Commit `{metadata['commit'] or 'unavailable'}`",
        f"- Platform {metadata['platform']}, CPU {metadata['cpu']}, OMP_NUM_THREADS=2",
        f"- {metadata['repeats']} independent trials per size and mode, one first query and "
        f"{metadata['followups']} follow-up queries per stage per trial",
        '- Synthetic normalized 512-dimensional embeddings, horizontal packing, plaintext queries, threshold 0.7.',
        '- The timed query replays B-00 in every stage. An untimed query checks the remaining C enrollment after B is removed.',
        '- Dynamic and static execution order alternates by trial. Static uses a fresh worker for AB, ABC and AC. '
        'The same static ABC worker is used before and after C enrollment.',
        '', '## Membership and enrollment commands', '',
        '| People/company | Event | Trials | Dynamic RPC median (min–max) ms | Dynamic key setup median ms | Static prep median ms |',
        '| ---: | --- | ---: | ---: | ---: | ---: |',
    ]
    for size in SIZES:
        for phase, event in ((ABC_EMPTY, 'Join C'), (ABC, 'Enroll C'), (AC, 'Leave B')):
            commands = select(size, phase, 'dynamic', 'change')
            if phase == ABC:
                key_setup = '—'
                static_prep = metric(select(size, phase, 'static', 'change'), 'rpc_ms')
            else:
                key_setup = metric(commands, 'key_setup_ms')
                static_prep = metric(select(size, phase, 'static', 'setup'), 'setup_ms')
            lines.append(f'| {size} | {event} | {len(commands)} | {metric(commands, "rpc_ms", True)} | '
                         f'{key_setup} | {static_prep} |')

    lines += [
        '', 'Static prep measures worker startup plus `init` for a roster change, '
        'or the `add_many` RPC for C enrollment. Database packing is charged to the first query.',
        'Join and leave RPC times include the entire request and response. `key_setup_ms` covers roster '
        'activation inside the worker, including generation of the joint key and score conversion keys. '
        "The join RPC also includes the new company's database key generation.",
        '', '## Query costs', '',
        '| People/company | Stage | Mode | First RPC ms | Follow-up RPC ms | First packing ms | First CKKS core ms | '
        'Follow-up CKKS core ms | First / follow-up score key switch ms | Score blocks/query |',
        '| ---: | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |',
    ]
    for size in SIZES:
        for phase in PHASES:
            for mode in ('dynamic', 'static'):
                first = select(size, phase, mode, 'query', 'first')
                later = select(size, phase, mode, 'query', 'followup')
                lines.append(f'| {size} | {phase.name} | {mode} | {metric(first, "rpc_ms")} | '
                             f'{metric(later, "rpc_ms")} | {metric(first, "packing_build_ms")} | '
                             f'{metric(first, "ckks_core_ms")} | {metric(later, "ckks_core_ms")} | '
                             f'{metric(first, "score_switch_ms")} / {metric(later, "score_switch_ms")} | '
                             f'{first[0]["result_ciphertexts"]} |')

    lines += [
        '', 'All query cells are medians. RPC includes serialization and IPC. The CKKS core timer includes '
        'score key switching and excludes packing, fingerprint verification, and the FP64 reference check.',
        '', '## Database reuse verified in every trial', '',
        '| People/company | Dynamic cumulative DB encryptions, AB → ABC (C empty) → ABC → AC |',
        '| ---: | --- |',
    ]
    for size in SIZES:
        counts = [str(select(size, phase, 'dynamic', 'query', 'first')[0]['encrypt_count']) for phase in PHASES]
        lines.append(f'| {size} | {" → ".join(counts)} |')
    lines += [
        '', 'The checks cover serialized fingerprint equality for surviving enrollments, worker identity, '
        'joint-key epochs, database encryption counters, and agreement with the expected query decisions.',
        '', 'Raw timings are in `measurements.jsonl`. Actual fingerprints and per-stage checks are in '
        '`verification.jsonl`. Worker stderr is in `workers/`.', '',
    ]
    path.write_text('\n'.join(lines), encoding='utf-8')


def main():
    script = Path(sys.argv[1]).resolve()
    parser = argparse.ArgumentParser(prog=script.name, description='Benchmark 16 and 17 enrollments per company.')
    parser.add_argument('--repo', type=Path, help='MPHE checkout (auto-detected from cwd or script path)')
    parser.add_argument('--binary', type=Path, help='worker override (default: REPO/build/mpckks_membership)')
    parser.add_argument('--build', action='store_true', help='configure and build the Release worker before sampling')
    parser.add_argument('--output-dir', type=Path, help='parent for a new timestamped results directory')
    parser.add_argument('--repeats', type=positive_int, default=5, help='independent trials per size and mode (default: 5)')
    parser.add_argument('--followups', type=positive_int, default=5, help='follow-up queries per stage (default: 5)')
    parser.add_argument('--timeout', type=positive_int, default=120, help='worker RPC timeout in seconds (default: 120)')
    args = parser.parse_args(sys.argv[2:])
    if sys.version_info < (3, 10):
        parser.error('Python 3.10 or newer is required.')
    if args.build and args.binary:
        parser.error('--build uses the default worker path. Omit --binary when building.')
    try:
        repo = find_repo(args.repo, script)
    except ValueError as error:
        parser.error(str(error))
    if not (repo / 'scripts/cpp_worker.py').is_file():
        parser.error(f'MPHE worker client is missing under {repo}.')

    if args.build:
        subprocess.run(['cmake', '-S', str(repo), '-B', str(repo / 'build'), '-DCMAKE_BUILD_TYPE=Release'], check=True)
        subprocess.run(['cmake', '--build', str(repo / 'build'), '--parallel', '2'], check=True)
    binary = args.binary.expanduser().resolve() if args.binary else repo / 'build/mpckks_membership'
    if not binary.is_file() or not os.access(binary, os.X_OK):
        parser.error(f'Worker executable not found: {binary}. Build the checkout first or pass --build.')

    sys.path.insert(0, str(repo / 'scripts'))
    from cpp_worker import CppWorker

    started = datetime.now(timezone.utc)
    output_parent = args.output_dir.expanduser().resolve() if args.output_dir else repo / 'local/dynamic-membership-bench'
    output = output_parent / started.strftime('%Y%m%dT%H%M%S.%fZ')
    output.mkdir(parents=True, exist_ok=False)
    (output / 'workers').mkdir()
    metadata = dict(started_utc=started.isoformat(), commit=git_commit(repo), binary=str(binary),
                    platform=platform.platform(), cpu=cpu_model(), logical_cpus=os.cpu_count(),
                    omp_num_threads=2, repeats=args.repeats, followups=args.followups, timeout=args.timeout,
                    sizes=SIZES, threshold=THRESHOLD, packing='horizontal', query_mode='plain')
    (output / 'run.json').write_text(json.dumps(metadata, indent=2) + '\n', encoding='utf-8')
    print(f'Results directory: {output}', flush=True)
    with (output / 'measurements.jsonl').open('w', encoding='utf-8') as measurements, \
         (output / 'verification.jsonl').open('w', encoding='utf-8') as verification:
        bench = Benchmark(CppWorker, binary, output, measurements, verification, args.followups, args.timeout)
        for size in SIZES:
            people = embeddings(size)
            for trial in range(1, args.repeats + 1):
                modes = ('dynamic', 'static') if trial % 2 else ('static', 'dynamic')
                for mode in modes:
                    print(f'{size} per company | trial {trial}/{args.repeats} | {mode}', flush=True)
                    case = dict(per_company=size, trial=trial, mode=mode)
                    run = bench.run_dynamic if mode == 'dynamic' else bench.run_static
                    try:
                        run(case, people)
                    except (Exception, KeyboardInterrupt) as error:
                        write_record(verification, dict(case, event='failed', error=str(error)))
                        raise
        write_report(output / 'RESULTS.md', bench.samples, metadata)
    print(f'Complete: {output / "RESULTS.md"}', flush=True)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        sys.exit(f'Benchmark failed: {error}')
PYTHON
