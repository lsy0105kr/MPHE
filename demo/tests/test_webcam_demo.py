"""HTTP -> real ArcFace -> persistent OpenFHE worker lifecycle verification."""
import base64
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from http.server import HTTPServer

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'scripts'))
sys.path.insert(0, str(ROOT/'demo/scripts'))
import webcam_demo
import log_export
from webcam_demo import company_name


class DemoUtilityTests(unittest.TestCase):
    def test_company_names(self):
        self.assertEqual([company_name(i) for i in (0,25,26,27,51,52)], ['A','Z','AA','AB','AZ','BA'])

    def test_log_export_without_query(self):
        state = dict(companies=['A', 'B'], threshold=0.5, packing='none', query_mode='plain', worker={})
        gallery = [dict(id='e1', company='A', person='x|y', values=[0.1]*512)]
        text = log_export.render(state, gallery, [dict(time='00:00:00', kind='등록', detail='A: x')], [], None)
        self.assertIn('## 2. 등록 현황', text)
        self.assertIn('x\\|y', text)
        self.assertIn('(아직 질의가 없습니다)', text)


class WebcamPipelineTests(unittest.TestCase):
    def test_real_http_pipeline(self):
        required = ['local/models/buffalo_sc/w600k_mbf.onnx', 'local/images/obama-2012.jpg',
                    'local/images/obama-2009.jpg', 'local/images/biden.jpg', 'local/images/trump.jpg',
                    'local/images/bush.jpeg', 'build/mpckks_membership']
        if not all((ROOT/p).is_file() for p in required):
            self.skipTest('Prepare local research assets and build first')
        import cv2
        os.umask(0o077)
        measurements = []
        with tempfile.TemporaryDirectory() as directory:
            args = SimpleNamespace(parties=3, threshold=0.5, data_dir=Path(directory),
                model_root=ROOT/'local', model='buffalo_sc', binary=ROOT/'build/mpckks_membership')
            demo = webcam_demo.Demo(args)
            server = HTTPServer(('127.0.0.1', 0), webcam_demo.handler_for(demo))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            url = f'http://127.0.0.1:{server.server_port}'

            def get(path='/state'):
                with urlopen(url+path, timeout=120) as response:
                    return json.load(response)

            def post(path, fields, origin=url):
                request = Request(url+path, data=json.dumps(fields).encode(),
                    headers={'Content-Type':'application/json', 'Origin':origin})
                with urlopen(request, timeout=120) as response:
                    return json.load(response)

            def frame(name):
                image = cv2.imread(str(ROOT/'local/images'/name))
                scale = min(640/image.shape[1], 640/image.shape[0])
                return cv2.resize(image, None, fx=scale, fy=scale)

            def capture(image, **fields):
                if isinstance(image, str):
                    image = frame(image)
                ok, encoded = cv2.imencode('.jpg', image)
                self.assertTrue(ok)
                fields.pop('registered', None)
                return post('/capture', dict(image='data:image/jpeg;base64,'+
                    base64.b64encode(encoded).decode(), **fields))

            def query(image, allowed, templates):
                result = capture(image, action='query', registered=allowed)
                report = result['report']
                self.assertNotIn('registered_label',report['query'])
                self.assertNotIn('fp64',json.dumps(result['gate']))
                comparison=report['comparison']
                self.assertEqual(comparison['fp64']['allow'],report['query']['fp64_allow'])
                self.assertEqual(comparison['ckks']['allow'],result['gate']['allow'])
                self.assertGreaterEqual(comparison['fp64']['match_decide_ms'],0)
                self.assertGreaterEqual(comparison['ckks']['query_encrypt_match_decrypt_decide_ms'],0)
                self.assertNotIn('values',json.dumps(result['gate']))
                self.assertEqual(result['gate']['allow'], allowed)
                self.assertEqual(len(result['query_preview']), 8)
                self.assertGreaterEqual(report['trace_ms'], 0)
                trace = report['trace']
                self.assertEqual(trace['query_id'], report['query']['id'])
                self.assertEqual(trace['worker_id'], report['worker']['worker_id'])
                self.assertEqual(len(trace['score_ciphertexts']), templates)
                self.assertEqual([p['party'] for p in trace['partial_decryptions']], ['A','B','C'])
                self.assertEqual(trace['partial_decryptions'][0]['api'], 'MultipartyDecryptLead')
                self.assertTrue(all(p['api'] == 'MultipartyDecryptMain' for p in trace['partial_decryptions'][1:]))
                self.assertTrue(all(len(p['items']) == templates for p in trace['partial_decryptions']))
                self.assertEqual(trace['fusion_shares_per_score'], 3)
                self.assertTrue(report['passed'])
                self.assertEqual(report['templates'], templates)
                self.assertEqual(report['query']['ckks_allow'], allowed)
                self.assertEqual(report['query']['fp64_allow'], allowed)
                self.assertLessEqual(report['query']['max_abs_error'], 1e-4)
                measurements.append(dict(image=image, **result))
                saved = json.loads(Path(result['result_file']).read_text())
                self.assertEqual(saved['report']['query']['id'], report['query']['id'])
                return report

            try:
                initial = get()
                identity = initial['worker']['worker_id']
                self.assertEqual(initial['worker']['template_encrypt_count'], 0)
                with urlopen(url+'/?view=Gate&phase=6&scope=local') as response:
                    self.assertEqual(response.status, 200)
                    self.assertIn('protocolExplorer', response.read().decode())
                with urlopen(url) as response:
                    self.assertIn('getUserMedia', response.read().decode())
                with self.assertRaises(HTTPError) as denied:
                    post('/restart-worker', {}, origin='http://external.invalid')
                self.assertEqual(denied.exception.code, 403)
                for image in (frame('obama-2012.jpg')*0, cv2.hconcat([frame('obama-2012.jpg')]*2)):
                    with self.assertRaises(HTTPError):
                        capture(image, action='enroll', company='A', person='invalid')
                self.assertEqual(get()['worker']['template_encrypt_count'], 0)
                enrollment = capture('obama-2012.jpg', action='enroll', company='A', person='A-employee')
                first = query('obama-2009.jpg', True, 1)
                second = query('obama-2009.jpg', True, 1)
                self.assertEqual(first['worker']['worker_id'], identity)
                self.assertEqual(first['worker']['ciphertext_fingerprints'], second['worker']['ciphertext_fingerprints'])
                self.assertEqual(second['worker']['template_encrypt_count'], 1)
                a_fingerprint = second['worker']['ciphertext_fingerprints']
                policy = post('/threshold', dict(threshold=0.99))['state']
                self.assertEqual(policy['threshold'],0.99)
                self.assertEqual(policy['worker']['worker_id'], identity)
                query('obama-2009.jpg',False,1)
                for invalid in (1.5, True, '0.5', float('nan')):
                    with self.assertRaises(HTTPError):
                        post('/threshold',dict(threshold=invalid))
                self.assertEqual(get()['worker']['worker_id'],identity)
                restored_policy=post('/threshold',dict(threshold=0.5))['state']
                self.assertEqual(restored_policy['worker']['ciphertext_fingerprints'],a_fingerprint)
                query('obama-2009.jpg',True,1)
                self.assertEqual(demo.worker.call('status')['verified_fingerprints'], a_fingerprint)
                # Observer validation is not part of Gate's policy decision.
                real_call = demo.worker.call
                def simulated_observer_difference(op, **fields):
                    reply = real_call(op, **fields)
                    if op == 'query':
                        reply['passed'] = False
                        reply['query']['decision_mismatch'] = True
                    return reply
                with patch.object(demo.worker, 'call', side_effect=simulated_observer_difference):
                    observer_difference = capture('obama-2009.jpg', action='query', precision_debug=True)
                self.assertFalse(observer_difference['report']['passed'])
                self.assertTrue(observer_difference['gate']['allow'])
                self.assertNotIn('fp64',json.dumps(observer_difference['gate']))
                self.assertEqual(observer_difference['report']['precision_diagnostics']['input']['estimate']['kind'],'Estimated')
                self.assertNotIn('precision',json.dumps(observer_difference['gate']))
                self.assertEqual(observer_difference['report']['worker']['worker_id'],identity)
                query('biden.jpg', False, 1)
                added = capture('biden.jpg', action='enroll', company='B', person='B-employee')
                self.assertGreaterEqual(added['state']['last_update']['enrollment_encrypt_ms'], 0)
                after_add = query('biden.jpg', True, 2)
                self.assertEqual(after_add['worker']['template_encrypt_count'], 2)
                self.assertEqual(after_add['worker']['worker_id'], identity)
                for key, value in a_fingerprint.items():
                    self.assertEqual(after_add['worker']['ciphertext_fingerprints'][key], value)
                capture('trump.jpg', action='enroll', company='C', person='C-employee')
                for asset in ('/protocol_view.js','/protocol_view.css','/ckks_view.js','/speed_view.js'):
                    with urlopen(url+asset) as response:
                        self.assertEqual(response.status,200)
                for company in 'ABC':
                    inspection = get('/company-inspection?company='+company)
                    self.assertEqual(len(inspection['enrollments']), 1)
                    item = inspection['enrollments'][0]
                    self.assertEqual(item['company'], company)
                    self.assertEqual(item['dimensions'], 512)
                    self.assertEqual(len(item['ciphertext_sample']['residues']),4)
                    self.assertEqual(len(item['values_preview']), 8)
                    self.assertEqual(item['ciphertext_fingerprint'], demo.worker.status['ciphertext_fingerprints'][item['id']])
                with self.assertRaises(HTTPError):
                    get('/company-inspection?company=../')
                for entry in get()['enrollments']:
                    with urlopen(url+entry['image_url']) as response:
                        self.assertEqual(response.headers['Content-Type'], 'image/jpeg')
                restored = webcam_demo.Demo(args)
                self.assertEqual(len(restored.gallery), 3)
                try:
                    cold = restored.ensure_worker()
                    self.assertEqual(cold.status['template_encrypt_count'], 3)
                    self.assertNotEqual(cold.status['worker_id'], identity)
                    cold_query = cold.call('query', query=dict(id='cold-restored', registered=True,
                        values=restored.gallery[0]['values']))
                    self.assertTrue(cold_query['passed'])
                    self.assertTrue(cold_query['query']['ckks_allow'])
                    measurements.append(dict(stage='cold-start-three-enrollments', report=cold_query))
                finally:
                    restored.close()
                with self.assertRaises(HTTPError):
                    capture('obama-2012.jpg', action='enroll', company='A', person='A-employee')
                self.assertEqual(get()['worker']['template_encrypt_count'], 3)
                b_row = next(r for r in demo.gallery if r['company'] == 'B')
                b_path = demo.image_path(b_row)
                deleted = post('/delete-enrollment', dict(id=b_row['id']))
                self.assertEqual(deleted['state']['worker']['templates'], 2)
                self.assertFalse(b_path.exists())
                with self.assertRaises(HTTPError) as missing:
                    urlopen(url+'/enrollment-image?id='+b_row['id'])
                self.assertEqual(missing.exception.code, 404)
                after_ui_delete = query('biden.jpg', False, 2)
                self.assertNotIn(b_row['id'], after_ui_delete['worker']['ciphertext_fingerprints'])
                a_row = next(r for r in demo.gallery if r['company'] == 'A')
                demo.image_path(a_row).unlink()
                after_file_delete = query('obama-2009.jpg', False, 1)
                self.assertNotIn(a_row['id'], after_file_delete['worker']['ciphertext_fingerprints'])
                self.assertEqual(after_file_delete['worker']['template_encrypt_count'], 3)
                self.assertEqual(after_file_delete['worker']['worker_id'], identity)
                self.assertEqual(after_file_delete['worker']['key_generation_count'], 1)
                self.assertEqual(demo.worker.call('status')['verified_fingerprints'], after_file_delete['worker']['ciphertext_fingerprints'])
                # A failed worker cannot silently return a result for the old generation.
                demo.worker.process.kill()
                demo.worker.process.wait(timeout=5)
                with self.assertRaises(HTTPError) as reset:
                    capture('trump.jpg', action='query', registered=True)
                self.assertIn('retry', reset.exception.read().decode())
                reset_state = get()
                self.assertNotEqual(reset_state['worker']['worker_id'], identity)
                self.assertEqual(reset_state['worker']['templates'], 1)
                self.assertEqual(reset_state['worker']['template_encrypt_count'], 1)
                query('trump.jpg', True, 1)
                manual_reset = post('/restart-worker', {})['state']
                self.assertNotEqual(manual_reset['worker']['worker_id'], reset_state['worker']['worker_id'])
                query('trump.jpg', True, 1)
                query('bush.jpeg', False, 1)
                # Failed protocol request closes this worker. Restore next time, never reuse old output.
                with self.assertRaises(ValueError):
                    demo.worker.call('query', query=dict(id='bad', values=[1.0], registered=False))
                original_binary = args.binary
                args.binary = Path(directory)/'missing-worker-binary'
                unavailable = get()
                self.assertFalse(unavailable['worker']['ready'])
                self.assertIn('initialization failed', unavailable['worker']['error'])
                args.binary = original_binary
                recovered = get()
                self.assertNotEqual(recovered['worker']['worker_id'], manual_reset['worker']['worker_id'])
                query('trump.jpg', True, 1)
                last = demo.image_path(demo.gallery[0])
                last.unlink(); last.parent.rmdir()
                empty = get()
                self.assertEqual(empty['enrollments'], [])
                self.assertEqual(empty['worker']['templates'], 0)
                self.assertEqual(webcam_demo.Demo(args).gallery, [])
                with self.assertRaises(HTTPError):
                    capture('trump.jpg', action='query', registered=False)
            finally:
                server.shutdown()
                thread.join(timeout=5)
                server.server_close()
                demo.close()
        result_path = ROOT/'local/webcam/persistent-http-verification.results.json'
        result_path.write_text(json.dumps(measurements, indent=2))
        print('Persistent HTTP measurements:', result_path)


if __name__ == '__main__':
    unittest.main()
