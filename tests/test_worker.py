"""Real persistent-worker protocol tests; no model or camera needed."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from cpp_worker import CppWorker
from webcam_demo import company_name


def walsh(mask):
    return [(-1 if (i & mask).bit_count() % 2 else 1)/(512**0.5) for i in range(512)]


class PersistentWorkerTests(unittest.TestCase):
    def test_company_names(self):
        self.assertEqual([company_name(i) for i in (0,25,26,27,51,52)], ['A','Z','AA','AB','AZ','BA'])
    def test_ckks_metadata(self):
        with tempfile.TemporaryDirectory() as folder:
            worker = CppWorker(ROOT/'build/mpckks_membership', 3, Path(folder)/'worker.log')
            try:
                worker.call('init', threshold=0.7, enrollments=[dict(id='A',company='A',values=walsh(0))])
                values=[0.8*a+0.6*b for a,b in zip(walsh(0),walsh(511))]
                report=worker.call('query',query=dict(id='ckks-fixture',values=values),trace=True,precision_debug=True)
                self.assertTrue(report['passed'])
                comparison=report['comparison']
                self.assertEqual(comparison['fp64']['allow'],report['query']['fp64_allow'])
                self.assertEqual(comparison['ckks']['allow'],report['query']['ckks_allow'])
                self.assertEqual(comparison['fp64']['match_decide_ms'],report['fp64_ms'])
                self.assertEqual(comparison['ckks']['query_encrypt_match_decrypt_decide_ms'],report['ckks_core_ms'])
                self.assertGreaterEqual(report['worker_query_total_ms'],report['ckks_core_ms']+report['fp64_ms'])
                stages=sum(comparison['ckks'][k] for k in ('query_encrypt_ms','match_ms','partial_decrypt_ms','fusion_ms'))
                self.assertGreaterEqual(report['ckks_core_ms']+1e-6,stages)
                self.assertTrue(comparison['key_setup_excluded'])
                self.assertTrue(comparison['enrollment_encryption_excluded'])
                self.assertGreaterEqual(report['validation_ms'],0)
                diagnostic=report['precision_diagnostics']
                self.assertGreater(report['precision_diagnostics_ms'],0)
                for point in (diagnostic['input'],diagnostic['final'][0]):
                    self.assertEqual(point['estimate']['kind'],'Estimated')
                    self.assertAlmostEqual(point['estimate']['precision_bits']+point['estimate']['log_error'],point['metadata']['decode_reference_bits'])
                    self.assertGreater(point['metadata']['remaining_modulus_bits'],0)
                    self.assertGreater(point['metadata']['noise_scale_deg'],0)
                print('PRECISION',diagnostic)
                self.assertEqual(diagnostic['modulus_headroom']['kind'],'Unavailable')
                plain_run=worker.call('query',query=dict(id='debug-off',values=values),trace=True)
                self.assertIsNone(plain_run['precision_diagnostics'])
                self.assertIsNone(plain_run['precision_diagnostics_ms'])
                self.assertEqual(plain_run['worker']['key_generation_count'],1)
                self.assertEqual(plain_run['worker']['ciphertext_fingerprints'],report['worker']['ciphertext_fingerprints'])
                self.assertEqual(plain_run['worker']['worker_id'],report['worker']['worker_id'])
                config=report['worker']['ckks']
                self.assertEqual(config['logical_slots'],512)
                self.assertEqual(config['ring_complex_capacity'],config['ring_dimension']//2)
                before=report['trace']['query_metadata']
                after=report['trace']['score_ciphertexts'][0]['metadata']
                self.assertEqual(before['slots'],512)
                self.assertEqual(after['slots'],512)
                self.assertEqual(before['components'],2)
                self.assertEqual(after['components'],2)
                self.assertLessEqual(after['rns_towers'],before['rns_towers'])
                self.assertGreaterEqual(after['level'],before['level'])
                self.assertTrue(0<before['scale_bits']<200)
                fixture=dict(source_kind='synthetic Walsh metadata validation',
                    state=dict(companies=['A','B','C'],threshold=0.7,
                        enrollments=[dict(id='A',company='A',person='Synthetic template',image_url='')],
                        worker=dict(report['worker'],ready=True,generation=1)),
                    latest=dict(report=report,query_preview=values[:8],
                        gate=dict(query_id='ckks-fixture',worker_id=report['worker']['worker_id'],
                                  allow=True,best_score=report['query']['ckks_best'],threshold=0.7)))
                output=ROOT/'local/webcam/ckks-visualization-verification.results.json'
                output.parent.mkdir(parents=True,exist_ok=True)
                output.write_text(json.dumps(fixture,indent=2))
                print('CKKS metadata:',before,'->',after)
            finally:
                worker.close()

    def test_stale_response_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            worker = CppWorker(ROOT/'build/mpckks_membership', 2, Path(folder)/'worker.log')
            try:
                worker.call('init', threshold=0.7, enrollments=[])
                worker.responses.put(json.dumps(dict(ok=True,request_id='old-request',worker=worker.status)))
                with self.assertRaisesRegex(ValueError, 'does not match'):
                    worker.call('status')
                self.assertIsNotNone(worker.process.poll())
            finally:
                worker.close()

    def test_reuse_updates_and_restart_for_each_party_count(self):
        records = []
        for parties in (2, 3, 4, 8):
            with self.subTest(parties=parties), tempfile.TemporaryDirectory() as folder:
                def launch():
                    return CppWorker(ROOT/'build/mpckks_membership', parties, Path(folder)/'worker.log')
                worker = launch()
                initial = [dict(id='A', company='A', values=walsh(0))]
                def query(mask, allowed, target):
                    report = worker.call('query', query=dict(id='q', registered=allowed, values=walsh(mask)))
                    self.assertTrue(report['passed'])
                    self.assertEqual(report['query']['ckks_allow'], allowed)
                    self.assertEqual(report['query']['fp64_allow'], allowed)
                    self.assertLessEqual(report['query']['max_abs_error'], 1e-4)
                    self.assertEqual(set(report['worker']['ciphertext_fingerprints']), target)
                    records.append(dict(parties=parties, **report))
                    return report
                try:
                    setup = worker.call('init', threshold=0.7, enrollments=initial)['worker']
                    identity, fingerprint = setup['worker_id'], setup['ciphertext_fingerprints']['A']
                    first = query(0, True, {'A'})
                    second = query(0, True, {'A'})
                    self.assertEqual(first['worker']['worker_id'], second['worker']['worker_id'])
                    self.assertEqual(second['worker']['template_encrypt_count'], 1)
                    mixed = [0.8*a+0.6*b for a,b in zip(walsh(0),walsh(511))]
                    def policy_query(expected):
                        result = worker.call('query', query=dict(id='no-label', values=mixed), trace=True)
                        self.assertTrue(result['passed'])
                        self.assertEqual(result['query']['ckks_allow'], expected)
                        self.assertNotIn('registered_label', result['query'])
                        self.assertEqual(result['worker']['template_encrypt_count'], 1)
                        self.assertEqual(result['worker']['worker_id'], identity)
                        self.assertEqual(result['worker']['ciphertext_fingerprints']['A'], fingerprint)
                        self.assertEqual(len(result['trace']['partial_decryptions']),parties)
                        sample=result['trace']['query_sample']
                        self.assertEqual(len(sample['residues']),4)
                        self.assertTrue(all(0<=int(x)<int(sample['modulus']) for x in sample['residues']))
                        self.assertEqual(result['trace']['policy_revision'],result['worker']['policy_revision'])
                    policy_query(True)
                    worker.call('set_threshold',threshold=0.9)
                    policy_query(False)
                    worker.call('set_threshold',threshold=0.7)
                    policy_query(True)
                    before_add = query(1, False, {'A'})
                    added = worker.call('add', enrollment=dict(id='B', company='B', values=walsh(1)))
                    records.append(dict(parties=parties, operation='add', **added))
                    self.assertEqual(added['worker']['template_encrypt_count'], 2)
                    query(1, True, {'A', 'B'})
                    self.assertEqual(worker.call('status')['verified_fingerprints']['A'], fingerprint)
                    worker.call('remove', id='B')
                    after_delete = query(1, False, {'A'})
                    self.assertEqual(after_delete['worker']['worker_id'], identity)
                    self.assertEqual(after_delete['worker']['key_generation_count'], 1)
                    self.assertEqual(after_delete['worker']['template_encrypt_count'], 2)
                    self.assertEqual(worker.call('status')['verified_fingerprints']['A'], fingerprint)
                    worker.close()
                    worker = launch()
                    restored = worker.call('init', threshold=0.7, enrollments=initial)['worker']
                    self.assertNotEqual(restored['worker_id'], identity)
                    self.assertNotEqual(restored['ciphertext_fingerprints']['A'], fingerprint)
                    self.assertEqual(restored['template_encrypt_count'], 1)
                    query(0, True, {'A'})
                    worker.call('remove', id='A')
                    query(0, False, set())
                finally:
                    worker.close()
        output = ROOT/'local/webcam/worker-protocol-verification.results.json'
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(records, indent=2))
        print('Worker protocol measurements:', output)


if __name__ == '__main__':
    unittest.main()
