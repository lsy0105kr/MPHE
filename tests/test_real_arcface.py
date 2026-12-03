"""Optional integration checks using prepared local/demo-manifest.json and real ONNX."""
import copy
import json
import os
from pathlib import Path
import subprocess
import unittest
import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]


class RealDetectionTests(unittest.TestCase):
    def test_zero_and_multiple_faces(self):
        local = ROOT / 'local'
        data = json.loads((local/'demo-manifest.json').read_text())
        face = cv2.imread(str(local/'images/obama-2012.jpg'))
        face = cv2.resize(face, (400, 500))
        for name, image, count in [
            ('blank.png', np.zeros((500, 800, 3), dtype=np.uint8), 0),
            ('two-faces.png', np.concatenate([face, face], axis=1), 2),
        ]:
            path = local/'images'/name
            cv2.imwrite(str(path), image)
            invalid = copy.deepcopy(data)
            invalid['queries'][0]['image'] = 'images/'+name
            manifest = local/(name+'.manifest.json')
            manifest.write_text(json.dumps(invalid))
            output = local/(name+'.embeddings.json')
            env = dict(os.environ, MPLCONFIGDIR='/tmp/mphe-matplotlib', NO_ALBUMENTATIONS_UPDATE='1')
            result = subprocess.run([str(ROOT/'.venv/bin/python'), str(ROOT/'scripts/embed_manifest.py'),
                                     str(manifest), '--model-root', str(local), '--output', str(output)],
                                    capture_output=True, text=True, env=env)
            self.assertNotEqual(result.returncode, 0, result.stdout+result.stderr)
            self.assertIn(str(path), result.stderr)
            self.assertIn(f'detected {count}', result.stderr)
            self.assertFalse(output.exists())
            print(f'{name}: rejected (detected {count}), no output created')


if __name__ == '__main__':
    unittest.main()
