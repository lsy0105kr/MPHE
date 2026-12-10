#!/usr/bin/env python3
"""Loopback webcam capture adapter for the existing ArcFace/CKKS benchmark."""
import argparse
import base64
import hashlib
import json
import math
import os
import re
import uuid
from urllib.parse import urlparse, parse_qs
from pathlib import Path
import subprocess
import tempfile
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from embed_manifest import extract
from cpp_worker import CppWorker, WorkerError
import datasets
import log_export

ROOT = Path(__file__).resolve().parents[1]
PACKINGS = ('none', 'horizontal', 'vertical')
MAX_PEOPLE = 3000  # menu guard; vertical packing itself holds 8192


def company_name(index):
    name = ''
    while True:
        name = chr(65 + index % 26) + name
        if index < 26:
            return name
        index = index // 26 - 1


class Demo:
    def __init__(self, args):
        self.args = args
        self.companies = [company_name(i) for i in range(args.parties)]
        # Tests and older callers build args without this field; keep their encrypted-query behaviour.
        self.query_mode = getattr(args, 'query_mode', 'cipher')
        self.packing = getattr(args, 'packing', 'none')
        self.dataset_root = Path(getattr(args, 'dataset_root', ROOT/'local')).resolve()
        self.events, self.queries, self.last_result = [], [], None
        self._embedder = self._lfw_count = None
        self._embedding_cache = None
        self._cache_dirty = False
        self.directory = ROOT / 'local/webcam'
        self.directory.mkdir(parents=True, exist_ok=True)
        self.data_dir = Path(getattr(args, 'data_dir', ROOT/'local/enrollments')).resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.registry = self.data_dir/'registry.json'
        model_dir = args.model_root/'models'/args.model
        self.model_info = dict(model=args.model, model_sha256={
            p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(model_dir.glob('*.onnx'))})
        self.all_gallery = []
        if self.registry.exists():
            saved = json.loads(self.registry.read_text())
            if saved.get('schema') != 'mphe-webcam-registry-v1' or saved.get('model_info') != self.model_info:
                raise ValueError('Saved gallery model differs; use its original model or a separate --data-dir')
            self.all_gallery = saved['enrollments']
        self.gallery = [r for r in self.all_gallery if r['company'] in self.companies]
        self.sync_gallery()
        self.worker = None
        self.worker_generation = 0
        self.worker_error = None
        self.last_update = None

    def close(self):
        if self.worker is not None:
            self.worker.close()
            self.worker = None

    def ensure_worker(self, reject_reset=False):
        self.sync_gallery()
        restarted = False
        if self.worker is None or self.worker.process.poll() is not None:
            restarted = self.worker_generation > 0
            self.close()
            self.worker_generation += 1
            try:
                self.worker = CppWorker(self.args.binary, self.args.parties,
                    self.directory/('worker-'+uuid.uuid4().hex+'.log'), timeout=600, packing=self.packing)
                self.worker.call('init', threshold=self.args.threshold, enrollments=self.gallery)
                self.worker_error = None
                self.last_update = None
            except Exception as exc:
                self.close()
                self.worker_error = str(exc)
                raise WorkerError('Worker initialization failed: '+str(exc)) from exc
        try:
            current = set(self.worker.status['ciphertext_fingerprints'])
            desired = {r['id'] for r in self.gallery}
            removed, added, encrypt_ms = [], [], 0.0
            removed = sorted(current-desired)
            if len(removed) == 1:
                self.worker.call('remove', id=removed[0])
            elif removed:
                self.worker.call('remove_many', ids=removed)
            missing = [row for row in self.gallery if row['id'] not in current]
            added = [row['id'] for row in missing]
            if len(missing) == 1:
                encrypt_ms = self.worker.call('add', enrollment=missing[0])['enrollment_encrypt_ms']
            elif missing:
                encrypt_ms = self.worker.call('add_many', enrollments=missing)['enrollment_encrypt_ms']
            if removed or added:
                self.last_update = dict(added=added, removed=removed, enrollment_encrypt_ms=encrypt_ms)
        except WorkerError as exc:
            self.worker_error = str(exc)
            self.close()
            raise
        if restarted and reject_reset:
            raise WorkerError('Worker was restarted and gallery restored; retry this query')
        return self.worker

    def set_threshold(self, value):
        if type(value) not in (int, float) or not math.isfinite(value) or not -1 <= value <= 1:
            raise ValueError('Threshold must be finite and within [-1, 1]')
        worker = self.ensure_worker()
        worker.call('set_threshold', threshold=value)
        self.args.threshold = float(value)
        self.event('임계값', f'τ = {float(value)}')
        return dict(state=self.state())

    def event(self, kind, detail):
        self.events.append(dict(time=time.strftime('%H:%M:%S'), kind=kind, detail=detail))

    def settings(self, packing=None, query_mode=None):
        packing = self.packing if packing is None else packing
        query_mode = self.query_mode if query_mode is None else query_mode
        if packing not in PACKINGS or query_mode not in ('cipher', 'plain'):
            raise ValueError('Unknown packing or query path')
        if packing == 'vertical':
            query_mode = 'plain'  # the vertical layout only has a plaintext-query circuit
        self.query_mode = query_mode
        if packing != self.packing:
            # A layout is a property of the encrypted database: new keys, re-encrypted gallery.
            self.packing = packing
            self.close()
        self.ensure_worker()
        self.event('설정', f'패킹 {self.packing} · 질의 경로 {self.query_mode}')
        return dict(state=self.state())

    def embedding(self, key, raw):
        """Cached (values, jpeg) for a dataset image, or None when the image has no single usable face."""
        cache_file = self.dataset_root/('dataset-cache-'+self.args.model+'.json')
        if self._embedding_cache is None:
            self._embedding_cache = json.loads(cache_file.read_text()) if cache_file.is_file() else {}
        if key not in self._embedding_cache:
            if self._embedder is None:
                self._embedder = datasets.Embedder(self.args.model_root, self.args.model)
            try:
                self._embedding_cache[key] = self._embedder.embed(raw)[0]
            except ValueError:
                self._embedding_cache[key] = None
            self._cache_dirty = True
            done = len(self._embedding_cache)
            if done % 50 == 0:
                # Long bulk enrollments: show progress in the terminal and keep finished work if interrupted.
                print(f'[dataset] face embeddings cached: {done}', flush=True)
                cache_file.write_text(json.dumps(self._embedding_cache))
        return self._embedding_cache[key]

    def dataset_status(self):
        if self._lfw_count is None:
            folder = self.dataset_root/'lfw'/'lfw'
            self._lfw_count = sum(1 for _ in folder.iterdir()) if folder.is_dir() else 0
        count = lambda name: {c: sum(r['company'] == c and r.get('dataset') == name for r in self.gallery)
                              for c in self.companies}
        members = datasets.sor_members(self.dataset_root/'sor', fetch=False)
        mapping = datasets.sor_team_companies(members, self.companies) if members else {}
        teams = sorted({(m['team_id'], m['team']) for m in members})
        return dict(max_people=MAX_PEOPLE,
                    lfw=dict(available=self._lfw_count > 0, identities=self._lfw_count, enrolled=count('lfw')),
                    sor=dict(downloaded=bool(members), enrolled=count('sor'),
                             teams=[dict(team=name, company=mapping[team_id],
                                         members=sum(m['team_id'] == team_id for m in members))
                                    for team_id, name in teams]))

    def dataset_add(self, dataset, counts=None):
        self.sync_gallery()
        taken = {(r['company'], r['person']) for r in self.all_gallery}
        new, skipped = [], 0
        self._cache_dirty = False
        if dataset == 'lfw':
            counts = counts if isinstance(counts, dict) else {}
            wanted = {c: counts.get(c, 0) for c in self.companies}
            print(f'[dataset] LFW enrollment requested: {wanted} (about 0.2 s per new face)', flush=True)
            if any(type(n) is not int or n < 0 for n in wanted.values()) or not sum(wanted.values()):
                raise ValueError('Give a non-negative number of people per company (at least one in total)')
            if len(self.all_gallery)+sum(wanted.values()) > MAX_PEOPLE:
                raise ValueError(f'At most {MAX_PEOPLE} people in total')
            used = {r['person'] for r in self.all_gallery if r.get('dataset') == 'lfw'}
            candidates = iter(datasets.lfw_people(self.dataset_root/'lfw'))
            for company in self.companies:
                got = 0
                while got < wanted[company]:
                    try:
                        person, path = next(candidates)
                    except StopIteration:
                        raise ValueError('LFW has no more unused identities') from None
                    if person in used or (company, person) in taken:
                        continue
                    raw = path.read_bytes()
                    values = self.embedding('lfw/'+path.name, raw)
                    if values is None:
                        skipped += 1
                        continue
                    new.append((dict(company=company, person=person, source='LFW', dataset='lfw', values=values,
                                     image_sha256=hashlib.sha256(raw).hexdigest()), raw))
                    used.add(person)
                    got += 1
        elif dataset == 'sor':
            members = datasets.sor_members(self.dataset_root/'sor')
            mapping = datasets.sor_team_companies(members, self.companies)
            for member in members:
                company = mapping[member['team_id']]
                if (company, member['name']) in taken:
                    continue
                raw = (self.dataset_root/'sor'/member['file']).read_bytes()
                values = self.embedding('sor/'+member['file'], raw)
                if values is None:
                    skipped += 1
                    continue
                if raw[:2] != b'\xff\xd8':  # stored and served as JPEG
                    import cv2
                    import numpy as np
                    raw = cv2.imencode('.jpg', cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR))[1].tobytes()
                new.append((dict(company=company, person=member['name'], source=datasets.SOR_URL, dataset='sor',
                                 team=member['team'], values=values,
                                 image_sha256=hashlib.sha256(raw).hexdigest()), raw))
            if len(self.all_gallery)+len(new) > MAX_PEOPLE:
                raise ValueError(f'At most {MAX_PEOPLE} people in total')
        else:
            raise ValueError('Unknown dataset')
        if self._cache_dirty:
            (self.dataset_root/('dataset-cache-'+self.args.model+'.json')).write_text(json.dumps(self._embedding_cache))
        rows = []
        for row, image in new:
            row = dict(row, id='employee-'+uuid.uuid4().hex)
            label = re.sub(r'[^\w .-]', '_', row['person'], flags=re.UNICODE).strip(' .') or 'employee'
            target_dir = self.data_dir/row['company']
            target_dir.mkdir(exist_ok=True)
            target = target_dir/(label+'-'+row['id'][-8:]+'.jpg')
            target.write_bytes(image)
            row['image'] = str(target.relative_to(self.data_dir))
            rows.append(row)
        if rows:
            self.save_gallery(self.all_gallery+rows)
            self.ensure_worker()
        per_company = {c: sum(r['company'] == c for r in rows) for c in self.companies}
        self.event('데이터셋 추가', f'{dataset.upper()} +{len(rows)}명 {per_company} · 얼굴 검출 실패로 건너뜀 {skipped}')
        return dict(state=self.state(), added=len(rows), skipped=skipped)

    def dataset_remove(self, dataset):
        if dataset not in ('lfw', 'sor'):
            raise ValueError('Unknown dataset')
        self.sync_gallery()
        targets = [r for r in self.all_gallery if r.get('dataset') == dataset]
        for row in targets:
            self.image_path(row).unlink(missing_ok=True)
        if targets:
            self.save_gallery([r for r in self.all_gallery if r.get('dataset') != dataset])
            self.ensure_worker()
        self.event('데이터셋 삭제', f'{dataset.upper()} -{len(targets)}명')
        return dict(state=self.state(), removed=len(targets))

    def export_log(self):
        folder = ROOT/'local'/'logs'
        folder.mkdir(parents=True, exist_ok=True)
        filename = 'mphe-log-'+time.strftime('%Y%m%d-%H%M%S')+'.md'
        markdown = log_export.render(self.state(), self.gallery, self.events, self.queries, self.last_result)
        (folder/filename).write_text(markdown)
        return dict(markdown=markdown, filename=filename, file=str(folder/filename))

    def restart_worker(self):
        self.close()
        self.ensure_worker()
        return dict(state=self.state())

    def image_path(self, row):
        path = (self.data_dir/row['image']).resolve()
        if not path.is_relative_to(self.data_dir):
            raise ValueError('Invalid saved enrollment image path')
        return path

    def state(self):
        error = None
        try:
            worker = self.ensure_worker()
            worker_status = dict(worker.status, ready=True, generation=self.worker_generation)
        except WorkerError as exc:
            error = str(exc)
            worker_status = dict(ready=False, generation=self.worker_generation, error=error)
        return dict(companies=self.companies, threshold=self.args.threshold,
                    query_mode=self.query_mode, packing=self.packing, datasets=self.dataset_status(),
                    worker=worker_status, last_update=self.last_update,
                    enrollments=[dict(id=r['id'], company=r['company'], person=r['person'],
                                      image_url='/enrollment-image?id='+r['id']) for r in self.gallery])

    def inspection(self, company):
        if company not in self.companies:
            raise ValueError('Unknown company')
        worker = self.ensure_worker()
        return dict(company=company, worker_id=worker.status['worker_id'],
                    gallery_revision=worker.status['gallery_revision'],
                    scope='research observer preview; no process isolation or authorization',
                    enrollments=[dict(id=r['id'], company=r['company'], person=r['person'],
                        image_url='/enrollment-image?id='+r['id'], values_preview=r['values'][:8],
                        dimensions=len(r['values']), ciphertext_fingerprint=
                        worker.status['ciphertext_fingerprints'].get(r['id']), ciphertext_sample=
                        worker.status['ciphertext_samples'].get(r['id']))
                        for r in self.gallery if r['company'] == company])

    def commit_enrollment(self, row, image):
        self.sync_gallery()
        if any(r['company'] == row['company'] and r['person'] == row['person'] for r in self.all_gallery):
            raise ValueError('This employee label is already enrolled in that company')
        row = dict(row, id='employee-'+uuid.uuid4().hex)
        label = re.sub(r'[^\w .-]', '_', row['person'], flags=re.UNICODE).strip(' .') or 'employee'
        target_dir = self.data_dir/row['company']
        target_dir.mkdir(exist_ok=True)
        target = target_dir/(label+'-'+row['id'][-8:]+'.jpg')
        target.write_bytes(image)
        row['image'] = str(target.relative_to(self.data_dir))
        updated = self.all_gallery+[row]
        self.save_gallery(updated)
        self.ensure_worker()

    def save_gallery(self, updated):
        self.data_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode='w', dir=self.data_dir, delete=False) as f:
            json.dump(dict(schema='mphe-webcam-registry-v1', model_info=self.model_info,
                           enrollments=updated), f, allow_nan=False)
            temp_path = Path(f.name)
        temp_path.replace(self.registry)
        self.all_gallery = updated
        self.gallery = [r for r in updated if r['company'] in self.companies]

    def sync_gallery(self):
        # A deleted image means its stored embedding must no longer be searchable.
        existing = [r for r in self.all_gallery if self.image_path(r).is_file()]
        if len(existing) != len(self.all_gallery):
            self.save_gallery(existing)

    def delete_enrollment(self, identity):
        self.sync_gallery()
        row = next((r for r in self.gallery if r['id'] == identity), None)
        if row is None:
            raise ValueError('Enrollment not found; refresh the list')
        self.image_path(row).unlink(missing_ok=True)
        self.save_gallery([r for r in self.all_gallery if r['id'] != identity])
        self.event('등록 삭제', f"{row['company']}: {row['person']}")
        return dict(state=self.state())

    def import_session(self, session):
        session = session.resolve()
        if not session.is_relative_to(self.directory.resolve()):
            raise ValueError('Import a session under local/webcam')
        snapshots = sorted(session.glob('query-*/input.embeddings.json'), key=lambda p: p.stat().st_mtime)
        if not snapshots:
            raise ValueError('No saved query snapshot; previous labels cannot be recovered')
        data = json.loads(snapshots[-1].read_text())
        if any(data.get(k) != self.model_info[k] for k in ('model', 'model_sha256')):
            raise ValueError('Import model differs from current model')
        count = 0
        for row in data['enrollments']:
            if row['company'] not in self.companies:
                raise ValueError('Import company is outside current party count')
            if any(r['company'] == row['company'] and r['person'] == row['person'] for r in self.all_gallery):
                continue
            image = (session/row['id']/'capture.jpg').resolve()
            if not image.is_relative_to(session) or not image.is_file():
                raise ValueError('Missing original session enrollment image')
            self.commit_enrollment(row, image.read_bytes())
            count += 1
        return count

    def capture(self, body):
        request_started = time.perf_counter()
        self.ensure_worker(reject_reset=True)
        action = body.get('action')
        if action not in ('enroll', 'query'):
            raise ValueError('Unknown action')
        if action == 'enroll':
            company, person = body.get('company'), body.get('person', '').strip()
            if company not in self.companies or not person or len(person) > 80:
                raise ValueError('Choose a company and enter a person label (1..80 characters)')
        elif not self.gallery:
            raise ValueError('Enroll first')
        encoded = body.get('image', '')
        if not isinstance(encoded, str) or not encoded.startswith('data:image/jpeg;base64,'):
            raise ValueError('Expected a JPEG capture')
        image = base64.b64decode(encoded.split(',', 1)[1], validate=True)
        if not image or len(image) > 3*1024*1024:
            raise ValueError('Empty or oversized image')
        folder = Path(tempfile.mkdtemp(prefix=action+'-', dir=self.directory if action == 'query' else None))
        path = folder / 'capture.jpg'
        path.write_bytes(image)
        started = time.perf_counter()
        row = dict(id=folder.name, person='live-query', source='local webcam demo capture',
                   _path=path, _sha256=hashlib.sha256(image).hexdigest())
        data = dict(companies=self.companies, enrollments=[], queries=[])
        if action == 'enroll':
            row.update(company=company, person=person)
            data['enrollments'] = [row]
        else:
            data['queries'] = [row]
        # Reuse the batch extractor's one-face check, alignment and normalization.
        try:
            extracted = extract(data, self.args.model_root, self.args.model)
        except Exception:
            if action == 'enroll':
                path.unlink(missing_ok=True)
                folder.rmdir()
            raise
        extraction_ms = (time.perf_counter()-started)*1000
        if action == 'enroll':
            try:
                self.commit_enrollment(extracted['enrollments'][0], image)
                self.event('등록', f'{company}: {person} (웹캠)')
            finally:
                path.unlink(missing_ok=True)
                folder.rmdir()
            return dict(state=self.state(), extraction_ms=extraction_ms)
        self.sync_gallery()
        if not self.gallery:
            raise ValueError('All enrollment images were deleted; enroll first')
        query_gallery_ids = [r['id'] for r in self.gallery]
        worker = self.ensure_worker(reject_reset=True)
        worker_id = worker.status['worker_id']
        query = extracted['queries'][0]
        query_started = time.perf_counter()
        try:
            query_mode = body.get('query_mode', self.query_mode)
            if query_mode not in ('cipher', 'plain'):
                raise ValueError('query_mode must be "cipher" or "plain"')
            if self.packing == 'vertical':
                query_mode = 'plain'
            # Diagnostics always run; they are timed separately and never enter the core timers or the Gate object.
            report = worker.call('query', query=query, trace=True, query_mode=query_mode, precision_debug=True)
        except WorkerError as exc:
            self.worker_error = str(exc)
            self.close()
            raise
        worker_roundtrip_ms = (time.perf_counter()-query_started)*1000
        self.sync_gallery()
        if query_gallery_ids != [r['id'] for r in self.gallery]:
            self.ensure_worker()
            raise WorkerError('Enrollment images changed during matching; retry the query')
        if report['worker']['worker_id'] != worker_id or report['query']['id'] != query['id']:
            raise WorkerError('Worker result identity changed; retry the query')
        result_path = folder/'result.results.json'
        gate = dict(query_id=report['query']['id'], worker_id=worker_id,
                    threshold=report['query']['threshold'], allow=report['query']['ckks_allow'],
                    best_score=report['query']['ckks_best'])
        result = dict(gate=gate, report=report, query_preview=query['values'][:8], extraction_ms=extraction_ms,
                      worker_roundtrip_ms=worker_roundtrip_ms,
                      server_total_ms=(time.perf_counter()-request_started)*1000,
                      result_file=str(result_path))
        result_path.write_text(json.dumps(result, allow_nan=False))
        self.last_result = result
        self.queries.append(dict(time=time.strftime('%H:%M:%S'), id=gate['query_id'], packing=report.get('packing'),
            query_mode=report.get('query_mode'), templates=report['templates'], allow=gate['allow'],
            best=gate['best_score'], ckks_core_ms=report['ckks_core_ms'], fp64_ms=report['fp64_ms'],
            max_abs_error=report['query']['max_abs_error']))
        self.event('질의', f"{'PASS' if gate['allow'] else 'DENY'} · 점수 {gate['best_score']:.6f} · "
                   f"{report.get('packing')}/{report.get('query_mode')} · {report['templates']}명 · core {report['ckks_core_ms']:.1f} ms")
        return result



def handler_for(demo):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, payload, content_type='application/json'):
            raw = payload if isinstance(payload, bytes) else json.dumps(payload, allow_nan=False).encode()
            self.send_response(status)
            self.send_header('Content-Type', content_type)
            self.send_header('Content-Length', str(len(raw)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(raw)

        def valid_host(self):
            port = self.server.server_port
            return self.headers.get('Host') in (f'localhost:{port}', f'127.0.0.1:{port}')

        def do_GET(self):
            if not self.valid_host():
                self.reply(403, dict(error='Use the localhost URL'))
                return
            if urlparse(self.path).path == '/':
                self.reply(200, (ROOT/'scripts/webcam_demo.html').read_bytes(), 'text/html; charset=utf-8')
            elif self.path in ('/protocol_view.js', '/protocol_view.css', '/ckks_view.js', '/speed_view.js', '/error_view.js'):
                file = ROOT/'scripts'/self.path[1:]
                self.reply(200, file.read_bytes(), 'text/javascript; charset=utf-8' if file.suffix == '.js' else 'text/css; charset=utf-8')
            elif urlparse(self.path).path == '/company-inspection':
                company = parse_qs(urlparse(self.path).query).get('company', [''])[0]
                try:
                    self.reply(200, demo.inspection(company))
                except (ValueError, OSError) as exc:
                    self.reply(400, dict(error=str(exc)))
            elif urlparse(self.path).path == '/enrollment-image':
                demo.sync_gallery()
                identity = parse_qs(urlparse(self.path).query).get('id', [''])[0]
                row = next((r for r in demo.gallery if r['id'] == identity), None)
                if row is None:
                    self.reply(404, dict(error='Image not found'))
                else:
                    try:
                        self.reply(200, demo.image_path(row).read_bytes(), 'image/jpeg')
                    except FileNotFoundError:
                        demo.sync_gallery()
                        self.reply(404, dict(error='Image not found'))
            elif self.path == '/state':
                self.reply(200, demo.state())
            else:
                self.reply(404, dict(error='Not found'))

        def do_POST(self):
            if not self.valid_host() or self.headers.get('Origin') != 'http://' + self.headers.get('Host', ''):
                self.reply(403, dict(error='Open the demo from its local URL'))
                return
            if self.path not in ('/capture', '/delete-enrollment', '/restart-worker', '/threshold',
                                 '/settings', '/dataset', '/export-log'):
                self.reply(404, dict(error='Not found'))
                return
            try:
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 < length <= 4*1024*1024:
                    raise ValueError('Invalid request size')
                body = json.loads(self.rfile.read(length))
                if not isinstance(body, dict):
                    raise ValueError('Expected a JSON object')
                if self.path == '/settings':
                    self.reply(200, demo.settings(body.get('packing'), body.get('query_mode')))
                elif self.path == '/export-log':
                    self.reply(200, demo.export_log())
                elif self.path == '/dataset':
                    if body.get('op') == 'add':
                        self.reply(200, demo.dataset_add(body.get('dataset'), body.get('counts')))
                    elif body.get('op') == 'remove':
                        self.reply(200, demo.dataset_remove(body.get('dataset')))
                    else:
                        raise ValueError('Unknown dataset operation')
                elif self.path == '/threshold':
                    self.reply(200, demo.set_threshold(body.get('threshold')))
                elif self.path == '/restart-worker':
                    self.reply(200, demo.restart_worker())
                elif self.path == '/delete-enrollment':
                    self.reply(200, demo.delete_enrollment(body.get('id')))
                else:
                    self.reply(200, demo.capture(body))
            except (ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.TimeoutExpired) as exc:
                self.reply(400, dict(error=str(exc)))
    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--parties', type=int, default=3)
    parser.add_argument('--threshold', type=float, default=0.5)
    parser.add_argument('--data-dir', type=Path, default=ROOT/'local/enrollments')
    parser.add_argument('--import-session', type=Path, help='Import last saved gallery from an old webcam session')
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--query-mode', choices=('cipher', 'plain'), default='plain',
                        help='Default query path: plain = Gate plaintext q x Enc(x); cipher = Enc(q) x Enc(x)')
    parser.add_argument('--packing', choices=PACKINGS, default='none',
                        help='Database layout: none (1 person/ciphertext), horizontal (16), vertical (coordinate-wise)')
    parser.add_argument('--model-root', type=Path, default=ROOT/'local')
    parser.add_argument('--model', choices=('buffalo_sc', 'buffalo_l'), default='buffalo_sc')
    parser.add_argument('--binary', type=Path, default=ROOT/'build/mpckks_membership')
    args = parser.parse_args()
    if args.parties < 2:
        parser.error('--parties must be >= 2')
    if not math.isfinite(args.threshold) or not -1 <= args.threshold <= 1:
        parser.error('--threshold must be finite and within [-1,1]')
    args.model_root, args.binary = args.model_root.resolve(), args.binary.resolve()
    if not args.binary.is_file() or not (args.model_root/'models'/args.model).is_dir():
        parser.error('Build the C++ binary and prepare the local model first')
    os.umask(0o077)
    demo = Demo(args)
    if args.import_session:
        print(f'Imported {demo.import_session(args.import_session)} existing enrollments', flush=True)
    demo.ensure_worker()
    server = HTTPServer(('127.0.0.1', args.port), handler_for(demo))
    print(f'Open http://localhost:{args.port} in Windows Chrome/Edge', flush=True)
    print(f'Local captures and reports: {demo.directory}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        demo.close()


if __name__ == '__main__':
    main()
