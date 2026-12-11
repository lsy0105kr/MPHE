"""Input contract regressions. No model or private images required."""
import copy
import importlib.util
import json
import sys
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('embed', ROOT / 'scripts/embed_manifest.py')
embed = importlib.util.module_from_spec(spec)
spec.loader.exec_module(embed)


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        for i in range(3):
            (self.base / str(i)).write_bytes(bytes([i]))
        self.data = {'companies': ['A', 'B'],
                     'enrollments': [dict(id='e', company='A', person='p', image='0', source='user supplied')],
                     'queries': [dict(id='q', person='p', image='1', registered=True, source='user supplied'),
                                 dict(id='u', person='u', image='2', registered=False, source='user supplied')]}

    def tearDown(self):
        self.temp.cleanup()

    def test_valid(self):
        embed.validate_manifest(self.data, self.base)

    def test_more_companies(self):
        self.data['companies'] = [f'company-{i}' for i in range(12)]
        self.data['enrollments'][0]['company'] = 'company-11'
        embed.validate_manifest(self.data, self.base)

    def test_unknown_company(self):
        self.data['enrollments'][0]['company'] = 'Z'
        with self.assertRaisesRegex(ValueError, 'unknown company'):
            embed.validate_manifest(self.data, self.base)

    def test_same_photo_different_name(self):
        (self.base / '1').write_bytes((self.base / '0').read_bytes())
        with self.assertRaisesRegex(ValueError, 'different image'):
            embed.validate_manifest(self.data, self.base)

    def test_identity_conflict(self):
        self.data['queries'][1]['person'] = 'p'
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            embed.validate_manifest(self.data, self.base)

    def test_missing_source(self):
        del self.data['queries'][0]['source']
        with self.assertRaisesRegex(ValueError, 'source'):
            embed.validate_manifest(self.data, self.base)


class WorkerInputTests(unittest.TestCase):
    def test_malformed_embeddings(self):
        # Deliberately synthetic malformed payloads exercise the worker's embedding checks only.
        sys.path.insert(0, str(ROOT/'scripts'))
        from cpp_worker import CppWorker, WorkerError
        good = [1.0]+[0.0]*511
        cases = [('dimension', dict(id='e', company='A', values=[1.0])),
                 ('unit L2', dict(id='e', company='A', values=[0.0]*512)),
                 ('Unknown company', dict(id='e', company='Z', values=good)),
                 ('unit L2', dict(id='e', company='A', values=[1e308]*512))]
        for message, row in cases:
            with tempfile.TemporaryDirectory() as tmp:
                worker = CppWorker(ROOT/'build/mpckks_membership', 2, Path(tmp)/'worker.log')
                try:
                    with self.assertRaises(WorkerError) as raised:
                        worker.call('init', threshold=0.7, enrollments=[row])
                    self.assertIn(message, str(raised.exception))
                finally:
                    worker.close()


if __name__ == '__main__':
    unittest.main()
