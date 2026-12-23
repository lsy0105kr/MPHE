#!/usr/bin/env python3
"""Human-readable shell for one persistent dynamic-company OpenFHE worker."""
import argparse
from datetime import datetime
import json
import math
import os
from pathlib import Path
import shlex
import sys

from cpp_worker import CppWorker, WorkerError

ROOT = Path(__file__).resolve().parents[1]
HELP = """명령:
  add A alice --sample 0     합성 벡터 0으로 A사 alice 등록 (동작 확인용)
  add A alice ./alice.txt    파일의 실제 512차원 벡터 등록
  query alice               이 세션에서 등록했던 벡터로 질의
  query ./query.txt         파일의 벡터로 질의
  query --sample 0          합성 벡터로 질의
  join C / leave B          회사 가입 / 탈퇴 (최소 2개 회사)
  remove alice              등록 삭제
  threshold 0.7             판정 임계값 변경
  list                      현재 등록 목록
  status                    회사·등록·암호화 횟수·worker 상태
  fingerprints              DB를 재직렬화한 fingerprint 확인
  help / quit               도움말 / 종료
파일 형식: 숫자 512개(공백/줄바꿈 구분), JSON 배열 또는 {\"values\": [...]}.
벡터는 L2 정규화돼 있어야 합니다. 종료하면 DB와 키는 사라집니다.
query ID는 탈퇴·삭제 후에도 세션에 남은 입력 벡터를 사용합니다.
"""


class CommandError(ValueError):
    pass


def unit_vector(values):
    if not isinstance(values, list) or len(values) != 512:
        raise CommandError('벡터는 숫자 512개여야 합니다.')
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) for v in values):
        raise CommandError('벡터에는 숫자만 사용할 수 있습니다.')
    try:
        valid = all(math.isfinite(v) for v in values)
        norm = math.sqrt(sum(v * v for v in values))
    except (OverflowError, ValueError):
        valid, norm = False, 0
    if not valid or not math.isfinite(norm) or abs(norm - 1) > 1e-5:
        raise CommandError('유한한 숫자로 된 L2 정규화 벡터가 필요합니다 (norm=1).')
    return values


def read_vector(args):
    if len(args) == 2 and args[0] == '--sample':
        try:
            index = int(args[1])
        except ValueError as exc:
            raise CommandError('sample 번호는 0~511 정수입니다.') from exc
        if not 0 <= index < 512:
            raise CommandError('sample 번호는 0~511 정수입니다.')
        return [(-1 if (i & index).bit_count() % 2 else 1) / math.sqrt(512) for i in range(512)]
    if len(args) != 1:
        raise CommandError('벡터 파일 하나 또는 --sample 번호를 지정하세요.')
    try:
        text = Path(args[0]).read_text()
        if text.lstrip().startswith(('[', '{')):
            values = json.loads(text)
            if isinstance(values, dict):
                values = values.get('values')
        else:
            values = [float(item) for item in text.split()]
        return unit_vector(values)
    except (OSError, ValueError) as exc:
        raise CommandError(f'벡터 입력 오류: {exc}') from exc


class Shell:
    def __init__(self, worker):
        self.worker = worker
        self.active_rows = {}
        self.saved_vectors = {}
        self.last_query = None

    def status(self):
        s = self.worker.status
        print('활성 회사:', ' · '.join(s['active_companies']))
        print(f"등록 {s['templates']}명 | DB 암호화 {s['template_encrypt_count']}회 | "
              f"질의 {s['query_count']}회 | 임계값 {s['threshold']:g}")
        pending = ' (다음 질의에서 DB 블록 구성)' if s['packing']['pending_rebuild'] else ''
        print(f"공동키 세대 {s['membership_epoch']} | DB 블록 {s['packing']['stored_ciphertexts']}개{pending}")
        print(f"worker {s['worker_id']} | PID {self.worker.process.pid}")

    def execute(self, line):
        try:
            words = shlex.split(line, comments=True)
        except ValueError as exc:
            raise CommandError(str(exc)) from exc
        if not words:
            return True
        op, *args = words
        if op in ('quit', 'exit') and not args:
            return False
        if op == 'help' and not args:
            print(HELP)
        elif op == 'status' and not args:
            self.worker.call('status')
            self.status()
        elif op == 'list' and not args:
            if not self.active_rows:
                print('등록된 벡터가 없습니다.')
            for identity, company in sorted(self.active_rows.items()):
                print(f'{company}  {identity}')
        elif op == 'fingerprints' and not args:
            fingerprints = self.worker.call('status')['verified_fingerprints']
            if not fingerprints:
                print('등록된 DB가 없습니다.')
            for identity, digest in sorted(fingerprints.items()):
                print(f'{identity}: {digest}')
            if self.worker.status['packing']['pending_rebuild']:
                print('다음 query 후 DB 블록의 fingerprint를 확인할 수 있습니다.')
        elif op in ('join', 'leave') and len(args) == 1:
            company = args[0]
            active = self.worker.status['active_companies']
            if not company or (op == 'join' and company in active) or (op == 'leave' and company not in active):
                raise CommandError('회사 ID가 비어 있거나 현재 가입 상태와 맞지 않습니다.')
            if op == 'leave' and len(active) <= 2:
                raise CommandError('최소 2개 회사가 필요합니다.')
            self.worker.call(op, company=company)
            if op == 'leave':
                self.active_rows = {k: v for k, v in self.active_rows.items() if v != company}
            print(f"{company} {'가입' if op == 'join' else '탈퇴'} 완료")
            self.status()
        elif op == 'add' and len(args) >= 3:
            company, identity, *source = args
            if company not in self.worker.status['active_companies']:
                raise CommandError(f'{company}: 먼저 join으로 가입하세요.')
            if not identity or identity in self.active_rows:
                raise CommandError('등록 ID가 비어 있거나 이미 존재합니다.')
            values = read_vector(source)
            self.worker.call('add', enrollment=dict(id=identity, company=company, values=values))
            self.active_rows[identity] = company
            self.saved_vectors[identity] = values
            print(f'등록 완료: {company} / {identity} (다음 질의에서 DB 블록 구성)')
        elif op == 'remove' and len(args) == 1:
            identity = args[0]
            if identity not in self.active_rows:
                raise CommandError('등록되지 않은 ID입니다.')
            self.worker.call('remove', id=identity)
            del self.active_rows[identity]
            print(f'삭제 완료: {identity}')
        elif op == 'threshold' and len(args) == 1:
            try:
                value = float(args[0])
            except ValueError as exc:
                raise CommandError('임계값은 -1~1의 숫자입니다.') from exc
            if not math.isfinite(value) or not -1 <= value <= 1:
                raise CommandError('임계값은 -1~1의 숫자입니다.')
            self.worker.call('set_threshold', threshold=value)
            print(f'임계값: {value:g}')
        elif op == 'query' and args:
            values = self.saved_vectors[args[0]] if len(args) == 1 and args[0] in self.saved_vectors else read_vector(args)
            report = self.worker.call('query', query=dict(id='shell-query', values=values))
            if not report['passed']:
                raise WorkerError('CKKS/FP64 검증에 실패했습니다.')
            query = report['query']
            self.last_query = query
            decision = 'PASS' if query['ckks_allow'] else 'DENY'
            best = query['ckks_best']
            score_text = '없음' if best is None else f'{best:.6f}'
            print(f"{decision} | 최고 점수 {score_text} | 임계값 {query['threshold']:g}")
            for score in query['scores']:
                print(f"  {score['company']} / {score['template']}: {score['ckks']:.6f}")
            print(f"오차 {query['max_abs_error']:.2e} | "
                  f"점수 전환 {report['score_switches']}개 | "
                  f"공동 복호화 {self.worker.status['parties']}-of-{self.worker.status['parties']}")
        else:
            raise CommandError('명령 형식을 확인하세요. help로 사용법을 볼 수 있습니다.')
        return True


def example(shell):
    """Run and verify membership transitions in the same worker, without user JSON."""
    worker = shell.worker
    identity = worker.status['worker_id']
    for command in ('add A alice --sample 0', 'add B bob --sample 1', 'query bob'):
        print(f'> {command}')
        shell.execute(command)
    before = worker.call('status')['verified_fingerprints']
    shell.execute('join C')
    if worker.call('status')['verified_fingerprints'] != before:
        raise WorkerError('가입 시 A·B DB가 변경됐습니다.')
    shell.execute('add C carol --sample 2')
    shell.execute('query carol')
    joined = worker.call('status')['verified_fingerprints']
    if any(joined[k] != v for k, v in before.items()):
        raise WorkerError('C 등록 시 A·B DB가 변경됐습니다.')
    shell.execute('leave B')
    shell.execute('query bob')
    if shell.last_query['ckks_allow']:
        raise WorkerError('B 탈퇴 후 질의가 거절되지 않았습니다.')
    shell.execute('query carol')
    if not shell.last_query['ckks_allow']:
        raise WorkerError('B 탈퇴 후 C 질의가 통과하지 못했습니다.')
    after = worker.call('status')['verified_fingerprints']
    if after != {k: v for k, v in joined.items() if k != 'bob'}:
        raise WorkerError('탈퇴 시 A·C DB가 변경됐습니다.')
    if worker.status['worker_id'] != identity or worker.status['template_encrypt_count'] != 3:
        raise WorkerError('worker 또는 DB 암호화 횟수가 예상과 다릅니다.')
    print('확인 완료: A·B → A·B·C → A·C, DB fingerprint 유지, 동일 worker, DB 암호화 3회')
    shell.status()


def main():
    parser = argparse.ArgumentParser(prog='mphe.sh', description='MPHE 대화형 명령 셸 (JSON 입력 불필요)')
    parser.add_argument('--parties', type=int, default=2, help='초기 회사 수 (기본: 2, A·B)')
    parser.add_argument('--threshold', type=float, default=0.7, help='초기 임계값 (기본: 0.7)')
    parser.add_argument('--binary', type=Path, default=ROOT / 'build/mpckks_membership')
    parser.add_argument('--example', action='store_true', help='합성 벡터로 A·B → A·B·C → A·C 자동 실행')
    args = parser.parse_args()
    if args.parties < 2:
        parser.error('회사 수는 2 이상이어야 합니다.')
    if not math.isfinite(args.threshold) or not -1 <= args.threshold <= 1:
        parser.error('임계값은 -1~1이어야 합니다.')
    if args.example and (args.parties != 2 or args.threshold != 0.7):
        parser.error('--example은 회사 수 2와 임계값 0.7을 사용합니다.')
    binary = args.binary.resolve()
    if not binary.is_file() or not os.access(binary, os.X_OK):
        parser.error(f'실행 파일이 없습니다: {binary}. 먼저 cmake --build build --parallel 2로 빌드하세요.')
    worker = None
    try:
        folder = ROOT / 'local/cli'
        folder.mkdir(parents=True, exist_ok=True)
        log = folder / f'worker-{datetime.now():%Y%m%d-%H%M%S-%f}-{os.getpid()}.log'
        print('OpenFHE worker 시작 중…', flush=True)
        worker = CppWorker(binary, args.parties, log, packing='horizontal', dynamic_companies=True)
        worker.call('init', threshold=args.threshold, enrollments=[])
        shell = Shell(worker)
        shell.status()
        print(f'worker 로그: {log}')
        if args.example:
            example(shell)
            return 0
        print('help: 명령 안내 | quit: 종료 | 합성 벡터: add A alice --sample 0')
        interactive = sys.stdin.isatty()
        while True:
            try:
                line = input('mphe> ' if interactive else '')
            except EOFError:
                break
            try:
                if not shell.execute(line):
                    break
            except CommandError as exc:
                print(f'오류: {exc}', file=sys.stderr)
                if not interactive:
                    return 1
        return 0
    except KeyboardInterrupt:
        print('\n종료합니다.')
        return 130
    except (OSError, WorkerError) as exc:
        print(f'실행 오류: {exc}', file=sys.stderr)
        return 1
    finally:
        if worker is not None:
            worker.close()


if __name__ == '__main__':
    raise SystemExit(main())
