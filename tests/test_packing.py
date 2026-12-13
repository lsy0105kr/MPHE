"""Packed database layouts and measured error stages on the real worker; no model or camera needed."""
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))
from cpp_worker import CppWorker, WorkerError
import log_export


def walsh(mask):
    return [(-1 if (i & mask).bit_count() % 2 else 1)/(512**0.5) for i in range(512)]


class PackingTests(unittest.TestCase):
    def run_layout(self, packing, modes, companies):
        rows = [dict(id=f'p{i:02d}', company=companies[i % len(companies)], values=walsh(i)) for i in range(20)]
        query = dict(id='q', values=[0.8*a+0.6*b for a, b in zip(walsh(7), walsh(511))])
        with tempfile.TemporaryDirectory() as folder:
            worker = CppWorker(ROOT/'build/mpckks_membership', 2, Path(folder)/'worker.log', timeout=600, packing=packing)
            try:
                worker.call('init', threshold=0.7, enrollments=rows[:17])
                worker.call('add_many', enrollments=rows[17:])
                self.assertEqual(worker.status['templates'], 20)
                self.assertEqual(worker.status['packing']['mode'], packing)
                for mode in modes:
                    report = worker.call('query', query=query, query_mode=mode, trace=True, precision_debug=True)
                    self.assertTrue(report['passed'])
                    self.assertTrue(report['query']['ckks_allow'])
                    self.assertAlmostEqual(report['query']['ckks_best'], 0.8, places=6)
                    self.assertEqual(len(report['query']['scores']), 20)
                    for score in report['query']['scores']:
                        self.assertLess(abs(score['ckks']-score['fp64']), 1e-4)
                    stages = report['error_stages']['stages']
                    self.assertGreaterEqual(len(stages), 3)
                    for stage in stages:
                        self.assertLess(stage['max_abs_error'], 1e-6)
                        self.assertGreater(stage['compared_slots'], 0)
                    self.assertEqual(len(report['trace']['score_ciphertexts']), report['comparison']['result_ciphertexts'])
                    for part in report['trace']['partial_decryptions']:
                        self.assertEqual(len(part['items']), report['comparison']['result_ciphertexts'])
                units = report['comparison']['result_ciphertexts']
                # Removing the matching person flips the decision after the lazy rebuild.
                worker.call('remove_many', ids=['p07'])
                self.assertTrue(packing == 'none' or worker.status['packing']['pending_rebuild'])
                after = worker.call('query', query=query, query_mode=modes[0])
                self.assertTrue(after['passed'])
                self.assertFalse(after['query']['ckks_allow'])
                self.assertEqual(len(after['query']['scores']), 19)
                return units
            finally:
                worker.close()

    def test_unpacked_error_stages(self):
        self.assertEqual(self.run_layout('none', ('plain', 'cipher'), 'AB'), 20)

    def test_horizontal_packs_sixteen_people(self):
        # 10 people per company -> one block ciphertext per company.
        self.assertEqual(self.run_layout('horizontal', ('plain', 'cipher'), 'AB'), 2)

    def test_vertical_single_result_ciphertext(self):
        self.assertEqual(self.run_layout('vertical', ('plain', 'cipher'), 'A'), 1)

    def test_diagonal_one_score_per_slot(self):
        # HyDia layout: both query paths, one result ciphertext, scores land in each person's own slot.
        self.assertEqual(self.run_layout('diagonal', ('plain', 'cipher'), 'A'), 1)

    def test_horizontal_reencrypts_only_changed_block(self):
        with tempfile.TemporaryDirectory() as folder:
            worker = CppWorker(ROOT/'build/mpckks_membership', 2, Path(folder)/'worker.log', packing='horizontal')
            try:
                rows = [dict(id=f'p{i:02d}', company='A', values=walsh(i)) for i in range(34)]  # blocks of 16, 16, 2
                worker.call('init', threshold=0.7, enrollments=rows[:33])
                query = dict(id='q', values=walsh(3))
                worker.call('query', query=query, query_mode='plain')
                before = worker.status
                self.assertEqual(before['packing']['stored_ciphertexts'], 3)
                worker.call('add', enrollment=rows[33])
                self.assertTrue(worker.call('query', query=query, query_mode='plain')['passed'])
                after = worker.status
                self.assertEqual(after['template_encrypt_count'] - before['template_encrypt_count'], 1)
                self.assertEqual(after['ciphertext_fingerprints']['p00'], before['ciphertext_fingerprints']['p00'])
                self.assertNotEqual(after['ciphertext_fingerprints']['p32'], before['ciphertext_fingerprints']['p32'])
            finally:
                worker.close()

    def test_log_export_without_query(self):
        state = dict(companies=['A', 'B'], threshold=0.5, packing='none', query_mode='plain', worker={})
        gallery = [dict(id='e1', company='A', person='x|y', values=[0.1]*512)]
        text = log_export.render(state, gallery, [dict(time='00:00:00', kind='등록', detail='A: x')], [], None)
        self.assertIn('## 2. 등록 현황', text)
        self.assertIn('x\\|y', text)
        self.assertIn('(아직 질의가 없습니다)', text)


if __name__ == '__main__':
    unittest.main()
