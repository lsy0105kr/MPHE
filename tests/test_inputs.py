"""Input contract regressions. No model or private images required."""
import copy
import importlib.util
import json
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


class CppTests(unittest.TestCase):
    def test_malformed_embeddings(self):
        # Deliberately synthetic malformed payloads exercise the ArcFace loader only.
        row = dict(id='e', company='A', values=[1.0]+[0.0]*511)
        data = dict(schema='mphe-embeddings-v1', source_kind='arcface', companies=['A', 'B'],
                    enrollments=[row], queries=[dict(id='q', registered=False, values=row['values'])])
        cases = [('dimension', lambda d: d['enrollments'][0].update(values=[1.0])),
                 ('unit L2', lambda d: d['enrollments'][0].update(values=[0.0]*512)),
                 ('Unknown company', lambda d: d['enrollments'][0].update(company='Z')),
                 ('nonfinite', lambda d: d['enrollments'][0].update(values=[1e308]*512))]
        with tempfile.TemporaryDirectory() as tmp:
            for message, mutate in cases:
                invalid = copy.deepcopy(data)
                mutate(invalid)
                path = Path(tmp) / 'invalid.json'
                path.write_text(json.dumps(invalid))
                result = subprocess.run([str(ROOT/'build/mpckks_membership'), '--benchmark', '--parties', '2',
                                         '--threshold', '0.7', '--input', str(path)], capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message if message != 'nonfinite' else 'unit L2', result.stderr)


if __name__ == '__main__':
    unittest.main()
