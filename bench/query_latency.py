#!/usr/bin/env python3
"""질의 latency 벤치마크: 패킹 방식 × 질의 경로(평문/암호문) × 한 회사의 인원수.

상주 C++ 워커에서 같은 공동 키와 같은 암호화 DB로 측정한다. 임베딩은 시드가 고정된 합성 단위벡터라
얼굴 데이터가 필요 없다(CKKS 연산 시간은 벡터 값과 무관). 결과는 RESULTS.md와 latest.json에 쓴다.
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
PACKING_LABEL = {'none': '없음 (1명/암호문)', 'horizontal': '가로 (16명/암호문)', 'vertical': '세로 (좌표별 512개)'}
MODE_LABEL = {'cipher': 'Enc(q) × Enc(x)', 'plain': '평문 q × Enc(x)'}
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
    parser.add_argument('--sizes', default='1,10,100', help='회사 A에 등록할 인원 (기본 1,10,100)')
    parser.add_argument('--packings', default=','.join(PACKINGS), help='측정할 패킹 (기본 none,horizontal,vertical)')
    parser.add_argument('--parties', type=int, default=3, help='키 조각을 가진 회사 수 (기본 3)')
    parser.add_argument('--repeats', type=int, default=5, help='칸마다 질의 횟수, 중앙값 보고 (기본 5)')
    parser.add_argument('--threshold', type=float, default=0.5)
    parser.add_argument('--seed', type=int, default=20261214)
    parser.add_argument('--binary', type=Path, default=ROOT / 'build/mpckks_membership')
    parser.add_argument('--no-write', action='store_true', help='화면에만 출력하고 결과 파일은 그대로 둠')
    args = parser.parse_args()
    sizes = sorted({int(s) for s in args.sizes.split(',')})
    packings = [p for p in args.packings.split(',') if p]
    if not sizes or sizes[0] < 1 or args.parties < 2 or args.repeats < 1 or any(p not in PACKINGS for p in packings):
        parser.error('sizes >= 1, parties >= 2, repeats >= 1, packings 는 none/horizontal/vertical')
    if not args.binary.is_file():
        parser.error(f'{args.binary} 가 없습니다. 먼저 빌드하세요 (cmake --build build)')

    rng = random.Random(args.seed)
    people = [random_unit(rng) for _ in range(sizes[-1])]
    # 질의: 0번 사람에 잡음을 섞어(코사인 약 0.78) 모든 인원수에서 한 명과 일치하게 한다.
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
                    warm = worker.call('query', query=query, query_mode='plain')  # 워밍업 겸 패킹 재구성
                    row = dict(packing=packing, people=size, build_ms=warm['packing_build_ms'])
                    for mode in modes:
                        row[mode] = measure(worker, query, mode, args.repeats)
                    results.append(row)
                    print(f"{packing:10s} 인원={size:5d}  " + '  '.join(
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
        print(f'저장: {HERE / "RESULTS.md"}, {HERE / "latest.json"}')


def render(report):
    rows = report['results']
    sizes = sorted({r['people'] for r in rows})
    packings = [p for p in PACKINGS if any(r['packing'] == p for r in rows)]
    cell = {(r['packing'], r['people']): r for r in rows}
    first = report['ckks'][packings[0]]
    lines = ['# 질의 latency 측정 결과', '',
             f"- 측정 시각: {report['date']}",
             f"- 회사(키 조각 보유자) {report['parties']}곳, 전원 회사 A에 등록",
             f"- CKKS: 링 차원 {first['ring_dimension']}, 깊이 {first['multiplicative_depth']}, 스케일 {first['configured_scale_bits']}비트",
             f"- 칸마다 질의 {report['repeats']}회의 중앙값. 공동 키 설정 시간(아래 표에 미포함): "
             + ', '.join(f"{PACKING_LABEL[p].split(' ')[0]} {report['key_setup_ms'][p]:.0f} ms" for p in packings),
             f"- 장비: 논리 CPU {report['environment']['cpus']}개, 워커는 OMP_NUM_THREADS=2, 단일 프로세스 순차 실행, 네트워크 없음",
             '- Core 시간 = 질의 인코딩/암호화 + 매칭 + 전 회사 부분 복호화 + Fusion + 판정. 얼굴 추출은 제외.', '']

    lines += ['## 1. 패킹 방식별 (평문 질의)', '',
              '| 인원 | ' + ' | '.join(PACKING_LABEL[p] + ' ms' for p in packings) + ' | 결과 암호문 수 (' + ' / '.join(
                  PACKING_LABEL[p].split(' ')[0] for p in packings) + ') |',
              '| ---: | ' + ' | '.join('---:' for _ in packings) + ' | --- |']
    for size in sizes:
        lines.append(f'| {size} | ' + ' | '.join(f"{cell[(p, size)]['plain']['ckks_core_ms']:.1f}" for p in packings)
                     + ' | ' + ' / '.join(str(cell[(p, size)]['plain']['result_ciphertexts']) for p in packings) + ' |')

    lines += ['', '## 2. 평문 질의 대 암호문 질의', '',
              '| 패킹 | 인원 | Enc(q) × Enc(x) ms | 평문 q × Enc(x) ms | 평문 / 암호문 | 평문 FP64 µs |',
              '| --- | ---: | ---: | ---: | ---: | ---: |']
    for packing in packings:
        for size in sizes:
            r = cell[(packing, size)]
            if 'cipher' not in r:
                continue
            c, p = r['cipher'], r['plain']
            lines.append(f"| {PACKING_LABEL[packing]} | {size} | {c['ckks_core_ms']:.1f} | {p['ckks_core_ms']:.1f} | "
                         f"{p['ckks_core_ms'] / c['ckks_core_ms']:.2f} | {p['fp64_ms'] * 1000:.2f} |")

    lines += ['', '## 3. 단계별 시간', '',
              '| 패킹 | 인원 | 질의 경로 | Core ms | 1인당 ms | 질의 준비 ms | 매칭 ms | 부분 복호화 ms | Fusion ms | 패킹 재구성 ms |',
              '| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for r in rows:
        for mode in ('cipher', 'plain'):
            if mode not in r:
                continue
            m = r[mode]
            lines.append(f"| {PACKING_LABEL[r['packing']]} | {r['people']} | {MODE_LABEL[mode]} | {m['ckks_core_ms']:.1f} | "
                         f"{m['ckks_core_ms'] / r['people']:.1f} | {m['query_encrypt_ms']:.2f} | {m['match_ms']:.1f} | "
                         f"{m['partial_decrypt_ms']:.1f} | {m['fusion_ms']:.1f} | {r['build_ms']:.0f} |")

    lines += ['', '## 4. 정확성 확인', '',
              '| 패킹 | 인원 | 질의 경로 | 최고 점수 | 판정 | FP64 대비 최대 오차 | FP64와 일치 |',
              '| --- | ---: | --- | ---: | --- | ---: | --- |']
    for r in rows:
        for mode in ('cipher', 'plain'):
            if mode not in r:
                continue
            m = r[mode]
            lines.append(f"| {PACKING_LABEL[r['packing']]} | {r['people']} | {MODE_LABEL[mode]} | {m['best']:.6f} | "
                         f"{'통과' if m['allow'] else '거부'} | {m['max_abs_error']:.2e} | {'예' if m['agrees_with_fp64'] else '아니오'} |")
    lines += ['', '질의 준비는 암호문 질의에서 인코딩+암호화, 평문 질의에서 인코딩입니다. 패킹 재구성은 등록이 바뀐 뒤 '
              '첫 질의 때 드는 암호화 비용이며 core 시간에 넣지 않습니다. 세로 패킹은 평문 질의만 지원합니다. '
              '로컬 단일 실행의 중앙값이며 처리량 통계가 아닙니다.', '']
    return '\n'.join(lines)


if __name__ == '__main__':
    main()
