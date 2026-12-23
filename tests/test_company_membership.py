"""Exercise company-key scores and membership changes on the real CKKS worker."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from cpp_worker import CppWorker, WorkerError


def embedding(axis):
    return [(-1 if (i & axis).bit_count() % 2 else 1) / (512**0.5) for i in range(512)]


class CompanyMembershipTest(unittest.TestCase):
    def test_join_c_leave_b_preserves_survivor_ciphertexts(self):
        with tempfile.TemporaryDirectory() as folder:
            worker = CppWorker(ROOT / 'build/mpckks_membership', 2, Path(folder) / 'worker.log',
                               packing='horizontal', dynamic_companies=True)
            self.addCleanup(worker.close)
            process_id = worker.process.pid
            measurements = []

            def enrollment(company, axis):
                return dict(id=f'{company}-{axis}', company=company, values=embedding(axis))

            def query(axis, companies, expected, allow):
                report = worker.call('query', query=dict(id=f'q{axis}', values=embedding(axis)), trace=True)
                self.assertTrue(report['passed'])
                self.assertEqual(report['query_mode'], 'plain')
                self.assertLessEqual(report['query']['max_abs_error'], 1e-4)
                self.assertEqual(report['query']['ckks_allow'], allow)
                self.assertEqual(
                    {score['template'] for score in report['query']['scores']}, expected)
                self.assertEqual(report['worker']['active_companies'], companies)
                self.assertEqual(report['trace']['fusion_shares_per_score'], len(companies))
                self.assertEqual([item['party'] for item in report['trace']['partial_decryptions']], companies)
                self.assertEqual(report['score_switches'], len({score['unit'] for score in report['query']['scores']}))
                self.assertEqual(worker.process.pid, process_id)
                self.assertIsNone(worker.process.poll())
                measurements.append(dict(epoch=report['worker']['membership_epoch'],
                                         query_axis=axis, allow=allow,
                                         max_abs_error=report['query']['max_abs_error'],
                                         encrypt_count=report['worker']['template_encrypt_count']))
                return report['worker']

            def fingerprints():
                return worker.call('status')['verified_fingerprints']

            worker.call('init', threshold=0.7, enrollments=[enrollment('A', 0), enrollment('A', 3), enrollment('B', 1)])
            ab = query(1, ['A', 'B'], {'A-0', 'A-3', 'B-1'}, True)
            ab_fingerprints = fingerprints()
            self.assertEqual(ab['membership_epoch'], 1)
            self.assertEqual(ab['template_encrypt_count'], 2)

            joined = worker.call('join', company='C')['worker']
            self.assertEqual(joined['membership_epoch'], 2)
            self.assertEqual(joined['template_encrypt_count'], ab['template_encrypt_count'])
            self.assertEqual(fingerprints(), ab_fingerprints)
            joined_query = query(1, ['A', 'B', 'C'], {'A-0', 'A-3', 'B-1'}, True)
            self.assertEqual(joined_query['template_encrypt_count'], ab['template_encrypt_count'])
            worker.call('add', enrollment=enrollment('C', 2))
            abc = query(2, ['A', 'B', 'C'], {'A-0', 'A-3', 'B-1', 'C-2'}, True)
            abc_fingerprints = fingerprints()
            self.assertEqual(abc['template_encrypt_count'], ab['template_encrypt_count'] + 1)
            for person, digest in ab_fingerprints.items():
                self.assertEqual(abc_fingerprints[person], digest)

            left = worker.call('leave', company='B')
            self.assertEqual(left['removed'], 1)
            self.assertEqual(left['worker']['active_companies'], ['A', 'C'])
            self.assertEqual(left['worker']['membership_epoch'], 3)
            expected_survivors = {p: abc_fingerprints[p] for p in ('A-0', 'A-3', 'C-2')}
            self.assertEqual(fingerprints(), expected_survivors)
            ac = query(1, ['A', 'C'], {'A-0', 'A-3', 'C-2'}, False)
            query(2, ['A', 'C'], {'A-0', 'A-3', 'C-2'}, True)
            self.assertEqual(ac['template_encrypt_count'], abc['template_encrypt_count'])
            self.assertEqual({ab['worker_id'], abc['worker_id'], ac['worker_id']}, {ab['worker_id']})
            self.assertEqual(len({s['public_key_fingerprint'] for s in (ab, abc, ac)}), 3)
            self.assertEqual(fingerprints(), expected_survivors)
            print('MEMBERSHIP', json.dumps(dict(worker_id=ab['worker_id'], process_id=process_id,
                  join_ab_fingerprints_preserved=True, leave_ac_fingerprints_preserved=True,
                  measurements=measurements), sort_keys=True))
            with self.assertRaisesRegex(WorkerError, 'Unknown company'):
                worker.call('add', enrollment=enrollment('B', 1))


    def test_multiple_blocks_and_replaced_row(self):
        with tempfile.TemporaryDirectory() as folder:
            worker = CppWorker(ROOT / 'build/mpckks_membership', 2, Path(folder) / 'worker.log',
                               packing='horizontal', dynamic_companies=True)
            self.addCleanup(worker.close)
            rows = [dict(id=f'A-{i:02}', company='A', values=embedding(i)) for i in range(17)]
            rows.append(dict(id='B', company='B', values=embedding(31)))
            worker.call('init', threshold=0.7, enrollments=rows)

            def query(axis, allowed, blocks):
                report = worker.call('query', query=dict(id='q', values=embedding(axis)),
                                     query_mode='plain', precision_debug=True)
                self.assertTrue(report['passed'])
                self.assertEqual(report['query']['ckks_allow'], allowed)
                self.assertEqual(report['score_switches'], blocks)
                self.assertEqual(len(report['precision_diagnostics']['final']), blocks)
                return report['worker']

            query(16, True, 3)
            before = worker.call('status')['verified_fingerprints']
            worker.call('join', company='C')
            worker.call('add_many', enrollments=[
                dict(id=f'C-{i:02}', company='C', values=embedding(32+i)) for i in range(17)])
            abc = query(48, True, 5)
            self.assertEqual(abc['template_encrypt_count'], 5)
            abc_fingerprints = worker.call('status')['verified_fingerprints']
            for person, digest in before.items():
                self.assertEqual(abc_fingerprints[person], digest)
            worker.call('leave', company='B')
            ac = query(31, False, 4)
            self.assertEqual(ac['template_encrypt_count'], 5)
            self.assertEqual(worker.call('status')['verified_fingerprints'],
                             {p: digest for p, digest in abc_fingerprints.items() if p != 'B'})
            # Replacing values under the same ID must invalidate its cached block.
            worker.call('remove', id='A-16')
            worker.call('add', enrollment=dict(id='A-16', company='A', values=embedding(63)))
            replaced = query(16, False, 4)
            query(63, True, 4)
            self.assertEqual(replaced['template_encrypt_count'], 6)
            after = worker.call('status')['verified_fingerprints']
            self.assertNotEqual(after['A-16'], before['A-16'])
            self.assertEqual(after['A-00'], before['A-00'])
            for person in (f'C-{i:02}' for i in range(17)):
                self.assertEqual(after[person], abc_fingerprints[person])


if __name__ == '__main__':
    unittest.main()
