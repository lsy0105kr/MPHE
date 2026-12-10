"""Markdown export of everything the demo UI shows: settings, plaintext previews, ciphertexts, messages, timings."""
import time


def _fmt(value, digits=6):
    if value is None:
        return '—'
    if isinstance(value, bool):
        return 'yes' if value else 'no'
    if isinstance(value, float):
        return f'{value:.{digits}f}' if abs(value) >= 1e-4 or value == 0 else f'{value:.3e}'
    return str(value).replace('|', '\\|').replace('\n', ' ')


def _table(headers, rows):
    if not rows:
        return ['(없음)', '']
    lines = ['| ' + ' | '.join(headers) + ' |', '| ' + ' | '.join('---' for _ in headers) + ' |']
    lines += ['| ' + ' | '.join(_fmt(cell) for cell in row) + ' |' for row in rows]
    return lines + ['']


def _vector(values):
    return '[' + ', '.join(f'{float(v):.5f}' for v in values) + ', …]' if values else '—'


def _residues(sample):
    return ', '.join(sample['residues']) if sample and sample.get('residues') else '—'


def render(state, gallery, events, queries, last):
    """state: Demo.state(); gallery: registry rows; events/queries: session history; last: last query result or None."""
    worker = state.get('worker') or {}
    packing = worker.get('packing') or {}
    ckks = worker.get('ckks') or {}
    fingerprints = worker.get('ciphertext_fingerprints') or {}
    samples = worker.get('ciphertext_samples') or {}
    names = {r['id']: r['person'] for r in gallery}
    out = ['# MPHE 데모 로그', '', f"저장 시각: {time.strftime('%Y-%m-%d %H:%M:%S')}", '',
           '단일 프로세스 연구용 시뮬레이터의 관찰자 기록입니다. 평문 미리보기와 FP64 점수는 실제 Gate가 보는 정보가 아닙니다.', '',
           '## 1. 설정과 워커 상태', '']
    out += _table(['항목', '값'], [
        ['회사 (키 조각 보유자)', ', '.join(state['companies'])],
        ['임계값 τ', state['threshold']],
        ['패킹 방식', state.get('packing')],
        ['기본 질의 경로', state.get('query_mode')],
        ['워커 ID / 세대', f"{worker.get('worker_id')} / {worker.get('generation')}"],
        ['공동 공개키 지문', worker.get('public_key_fingerprint')],
        ['링 차원 / 슬롯', f"{ckks.get('ring_dimension')} / {ckks.get('logical_slots')}"],
        ['곱셈 깊이 / 스케일 비트', f"{ckks.get('multiplicative_depth')} / {ckks.get('configured_scale_bits')}"],
        ['암호문당 인원 / 보관 암호문 수', f"{packing.get('people_per_ciphertext')} / {packing.get('stored_ciphertexts')}"],
        ['패킹 재구성 시간 ms', packing.get('last_build_ms')],
        ['키 설정 시간 ms', worker.get('key_setup_ms')],
        ['등록 인원 / 암호화 횟수', f"{worker.get('templates')} / {worker.get('template_encrypt_count')}"],
        ['질의 횟수', worker.get('query_count')]])

    out += ['## 2. 등록 현황 (평문 미리보기와 암호문)', '']
    out += _table(['회사', '인원'], [[c, sum(r['company'] == c for r in gallery)] for c in state['companies']])
    out += _table(['회사', '이름', '데이터', '평문 x[0:8]', '암호문 지문', '암호문 표본 (c0 / limb 0)'],
                  [[r['company'], r['person'], r.get('dataset', 'webcam'), _vector(r['values'][:8]),
                    fingerprints.get(r['id']), _residues(samples.get(r['id']))]
                   for r in sorted(gallery, key=lambda r: (r['company'], r['person']))])

    out += ['## 3. 세션 이벤트', '']
    out += _table(['시각', '종류', '내용'], [[e['time'], e['kind'], e['detail']] for e in events])

    out += ['## 4. 질의 이력', '']
    out += _table(['시각', '질의 ID', '패킹', '질의 경로', '인원', '판정', '최고 점수', 'CKKS core ms', 'FP64 ms', '최대 오차'],
                  [[q['time'], q['id'], q['packing'], q['query_mode'], q['templates'], 'PASS' if q['allow'] else 'DENY',
                    q['best'], q['ckks_core_ms'], q['fp64_ms'], q['max_abs_error']] for q in queries])

    out += ['## 5. 마지막 질의 상세', '']
    if not last:
        return '\n'.join(out + ['(아직 질의가 없습니다)', ''])
    report, gate, trace = last['report'], last['gate'], last['report'].get('trace') or {}
    query = report['query']
    if report['worker'].get('worker_id') != worker.get('worker_id') or \
            report['worker'].get('gallery_revision') != worker.get('gallery_revision'):
        out += ['> 주의: 이 질의 이후 등록이나 워커가 바뀌었습니다. 아래는 질의 당시 기록입니다.', '']

    out += ['### 5.1 Gate 결과', '']
    out += _table(['항목', '값'], [['질의 ID', gate['query_id']], ['판정', 'PASS' if gate['allow'] else 'DENY'],
                                 ['최고 CKKS 점수', gate['best_score']], ['임계값', gate['threshold']],
                                 ['패킹 / 질의 경로', f"{report.get('packing')} / {report.get('query_mode')}"],
                                 ['FP64 판정과 일치', not query['decision_mismatch']]])

    out += ['### 5.2 평문과 암호문', '']
    out += _table(['항목', '값'], [
        ['질의 평문 q[0:8]', _vector(last.get('query_preview'))],
        ['질의 암호문 지문', trace.get('query_ciphertext') or '없음 (평문 질의)'],
        ['질의 암호문 표본', _residues(trace.get('query_sample'))],
        ['Gate 연산', trace.get('operation')]])
    out += ['결과 암호문:', '']
    out += _table(['단위', '회사', '지문', '레벨', 'RNS limb', 'Q 비트', '스케일 비트', '표본 (c0 / limb 0)'],
                  [[c['template'], c['company'], c['fingerprint'], c['metadata']['level'], c['metadata']['rns_towers'],
                    c['metadata']['remaining_modulus_bits'], c['metadata']['scale_bits'], _residues(c['sample'])]
                   for c in trace.get('score_ciphertexts', [])])

    out += ['### 5.3 통신 내역', '']
    units = len(trace.get('score_ciphertexts', []))
    messages = [['1 키 설정', '회사 전체', '키 결합 역할', '공개키·평가키 기여분 (비밀키 조각은 보내지 않음)'],
                ['1 키 설정', '키 결합 역할', '회사 전체·Gate', f"공동 공개키 {worker.get('public_key_fingerprint')}"]]
    for company in state['companies']:
        messages.append(['2 등록', f'회사 {company}', 'Gate',
                         f"공동 공개키로 암호화한 템플릿 {sum(r['company'] == company for r in gallery)}명분"])
    messages.append(['3 질의', 'Gate 웹캠', 'Gate', '평문 질의 (암호화 없음)' if report.get('query_mode') == 'plain'
                     else f"질의 암호문 {trace.get('query_ciphertext')}"])
    messages.append(['4 연산', 'Gate', 'Gate', f"{trace.get('operation')} → 결과 암호문 {units}개"])
    for part in trace.get('partial_decryptions', []):
        messages.append(['5 부분 복호화', 'Gate', f"회사 {part['party']}", f'결과 암호문 {units}개'])
        messages.append(['5 부분 복호화', f"회사 {part['party']}", 'Gate', f"{part['api']} 조각 {len(part['items'])}개"])
    messages.append(['6 Fusion', 'Gate', 'Gate', f"암호문마다 조각 {trace.get('fusion_shares_per_score')}개 결합 → 점수 → 임계값 판정"])
    out += _table(['단계', '보낸 쪽', '받는 쪽', '내용'], messages)
    out += ['부분 복호화 조각:', '']
    out += _table(['회사', 'API', '단위', '조각 지문'],
                  [[part['party'], part['api'], item['template'], item['fingerprint']]
                   for part in trace.get('partial_decryptions', []) for item in part['items']])

    out += ['### 5.4 점수 (관찰자 비교)', '']
    out += _table(['회사', '이름', '결과 단위', 'FP64 기준', 'CKKS 복원', '|오차|'],
                  [[s['company'], names.get(s['template'], s['template']), s.get('unit', s['template']),
                    f"{s['fp64']:.9f}", f"{s['ckks']:.9f}", f"{abs(s['fp64'] - s['ckks']):.3e}"] for s in query['scores']])

    out += ['### 5.5 성능', '']
    comparison = report['comparison']
    out += _table(['구간', 'ms'], [
        ['얼굴 추출', last.get('extraction_ms')], ['패킹 재구성 (등록 비용)', report.get('packing_build_ms')],
        ['질의 인코딩/암호화', report['query_encrypt_ms']], ['매칭', report['match_ms']],
        ['부분 복호화', report['partial_decrypt_ms']], ['Fusion', report['fusion_ms']],
        ['CKKS core 합계', report['ckks_core_ms']], ['FP64 core', report['fp64_ms']],
        ['CKKS / FP64 배수', comparison.get('core_time_ratio')],
        ['관찰자 검증', report['validation_ms']], ['관찰자 trace', report['trace_ms']],
        ['정밀도·오차 진단', report.get('precision_diagnostics_ms')],
        ['C++ 합계', report['worker_query_total_ms']], ['IPC 왕복', last.get('worker_roundtrip_ms')],
        ['서버 합계', last.get('server_total_ms')]])

    stages = (report.get('error_stages') or {}).get('stages') or []
    out += ['### 5.6 단계별 CKKS 오차', '']
    if stages:
        info = report['error_stages']
        out += [f"대상: {info.get('description')}", '', f"측정 방법: {info.get('method')}", '', f"참고: {info.get('note')}", '']
        first = stages[0]['max_abs_error'] or None
        out += _table(['단계', '최대 오차', 'RMS 오차', 'log2(최대 오차)', '첫 단계 대비', '레벨', '스케일 비트', '비교 슬롯 수'],
                      [[s['stage'], f"{s['max_abs_error']:.3e}", f"{s['rms_error']:.3e}", s['error_bits'],
                        f"×{s['max_abs_error'] / first:.2f}" if first else '—', s['level'], s['scale_bits'],
                        s['compared_slots']] for s in stages])
    else:
        out += ['(Precision debug를 켜고 질의하면 기록됩니다)', '']

    diagnostics = report.get('precision_diagnostics')
    out += ['### 5.7 공식 정밀도 추정', '']
    if diagnostics:
        rows = [['입력', diagnostics['input']]] + [[f"결과 {d['template']}", d] for d in diagnostics['final']]
        out += _table(['지점', '종류', 'log2 오차', '정밀도 비트', '슬롯 σ 추정'],
                      [[label, d['estimate'].get('kind'), d['estimate'].get('log_error'),
                        d['estimate'].get('precision_bits'), d['estimate'].get('slot_stddev_estimate')] for label, d in rows])
    else:
        out += ['(Precision debug를 켜고 질의하면 기록됩니다)', '']
    return '\n'.join(out)
