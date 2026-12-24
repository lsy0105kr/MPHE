"""Testbench table arithmetic on small hand-made score matrices; no model or worker needed."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'testbench'))
from evaluate import pairs, render, table_two


class TableTwoTests(unittest.TestCase):
    def test_gate_and_pair_rates(self):
        # 8 people: dev = even indices, test = odd (1, 3, 5, 7). Gate: gallery {1, 3}, outsiders {5, 7}.
        scores = np.full((8, 8), 0.05)
        np.fill_diagonal(scores, 0.9)
        scores[3, 3] = 0.4   # enrolled test person 3 scores low against their own template -> denied at 0.5
        scores[1, 5] = 0.7   # outsider 5 looks like enrolled person 1 -> passes at 0.5
        study = table_two(scores, 0.5, gate_people=2)
        self.assertEqual((study['dev_people'], study['test_people'], study['gate_people']), (4, 4, 2))
        row = next(row for row in study['rows'] if row['rule'] == 'Demo default')
        self.assertEqual(row['rule'], 'Demo default')
        self.assertEqual((row['false_non_matches'], study['test_genuine_pairs']), (1, 4))
        self.assertEqual((row['false_matches'], study['test_impostor_pairs']), (1, 12))
        self.assertEqual((row['enrolled_denied'], row['outsiders_passed']), (1, 1))
        self.assertAlmostEqual(row['fnir'], 0.5)
        self.assertAlmostEqual(row['fpir'], 0.5)
        genuine, impostor = pairs(scores, np.array([1, 3]))
        self.assertEqual((genuine.size, impostor.size), (2, 2))

    def test_render(self):
        base = dict(queries=3, latency_min_ms=1.0, latency_max_ms=3.0, result_ciphertexts=1, update_ms=20.0,
                    max_abs_error=1e-11, decisions_changed=0)
        rows = [dict(base, packing='horizontal', query=q, per_company=n, people=3*n, latency_ms=100.0*n)
                for q in ('encrypted', 'plaintext') for n in (16, 17)]
        scores = np.full((8, 8), 0.05)
        np.fill_diagonal(scores, 0.9)
        report = dict(date='d', dataset='toy', model='m', people=8, threshold=0.5, parties=3,
                      queries_per_configuration=20, table1=rows, table2=table_two(scores, 0.5, gate_people=2))
        text = render(report)
        self.assertIn('| horizontal | encrypted | 1600 | 1700 |', text)
        self.assertIn('| horizontal | plaintext | 17 | 51 | 1700 (1.0–3.0) | 1 | 20.0 | 1.00e-11 |', text)
        self.assertIn('| Demo default | — | 0.500 | 0.0000% (0 / 12) | 0.00% (0 / 4) | 0.00% (0 / 2) | 0.00% (0 / 2) | 0.00% (0 / 4) |', text)


if __name__ == '__main__':
    unittest.main()
