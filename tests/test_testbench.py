"""Testbench gate-rate arithmetic on a tiny hand-made gallery; no model or worker needed."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'testbench'))
from evaluate import rates, render


def axis(index, value=1.0):
    vector = np.zeros(4)
    vector[index] = value
    return vector


class RateTests(unittest.TestCase):
    def test_gate_rates(self):
        enrolled = np.array([axis(0), axis(1), axis(2), axis(3)])
        # Queries: person 0 matches (0.9), person 1 is a weak match (0.3), outsiders 2 and 3 score 0.6 and 0.1
        # against the two-person gallery.
        query = np.array([axis(0, 0.9), axis(1, 0.3), axis(0, 0.6), axis(1, 0.1)])
        result = rates(enrolled, query, 2, 0.5)
        self.assertEqual((result['enrolled_queries'], result['outsider_queries']), (2, 2))
        self.assertAlmostEqual(result['fnir'], 0.5)   # person 1 denied
        self.assertAlmostEqual(result['fpir'], 0.5)   # outsider 2 passes
        self.assertAlmostEqual(result['min_margin'], 0.1)
        self.assertIsNone(rates(enrolled, query, 4, 0.5)['fpir'])   # no outsiders left

    def test_render_without_cipher_rows(self):
        row = dict(packing='vertical', people=2, query_mode='plain', queries=2, result_ciphertexts=1, core_ms=1.0,
                   core_min_ms=1.0, core_max_ms=1.0, match_ms=1.0, partial_decrypt_ms=1.0, fusion_ms=1.0, fp64_ms=0.001,
                   rebuild_ms=5.0, max_abs_error=1e-11, decision_mismatches=0, enrolled_denied=0, outsider_passed=0,
                   enrolled_queries=2, outsider_queries=2, fnir=0.5, fpir=None, min_margin=0.1)
        report = dict(date='d', dataset='toy', model='m', threshold=0.5, parties=3, queries_per_configuration=2,
                      environment=dict(cpus=1), rows=[row], accuracy=dict(
                          people=4, genuine_pairs=4, impostor_pairs=12, genuine_mean=0.5, impostor_mean=0.0,
                          impostor_max=0.6, sweep=[dict(threshold=0.5, fnmr=0.25, fmr=0.0, false_matches=0)]))
        text = render(report)
        self.assertIn('0.50 ← gate', text)
        self.assertIn('| 2 | vertical | 1 |', text)
        self.assertIn('| 2 | 25.00% | 50.00% (2) | < 43.750% | — (2) |', text)   # 1-(1-3/12)^2 with no false match


if __name__ == '__main__':
    unittest.main()
