#!/usr/bin/env python3
"""Download only documented research demo assets into ignored local/. No inference."""
import hashlib
import json
from pathlib import Path
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / 'local'
ASSETS = [
 ('obama-2012.jpg', '8/8d/President_Barack_Obama.jpg', 'President_Barack_Obama.jpg', 'Pete Souza; US federal government public domain'),
 ('biden.jpg', '6/68/Joe_Biden_presidential_portrait.jpg', 'Joe_Biden_presidential_portrait.jpg', 'Adam Schultz; US federal government public domain'),
 ('trump.jpg', '5/56/Donald_Trump_official_portrait.jpg', 'Donald_Trump_official_portrait.jpg', 'Shealah Craighead; US federal government public domain'),
 ('obama-2009.jpg', 'e/e9/Official_portrait_of_Barack_Obama.jpg', 'Official_portrait_of_Barack_Obama.jpg', 'Pete Souza; CC BY 3.0 https://creativecommons.org/licenses/by/3.0/'),
 ('bush.jpeg', 'd/d4/George-W-Bush.jpeg', 'George-W-Bush.jpeg', 'Eric Draper; US federal government public domain'),
]


def download(url, dest):
    if dest.exists():
        return
    print(f'Downloading {url}', flush=True)
    req = urllib.request.Request(url, headers={'User-Agent': 'MPHE-ResearchPrototype/1.0 (local noncommercial reproducibility)'})
    with urllib.request.urlopen(req, timeout=120) as r:
        content = r.read()
    dest.write_bytes(content)


def main():
    (LOCAL / 'images').mkdir(parents=True, exist_ok=True)
    (LOCAL / 'models' / 'buffalo_sc').mkdir(parents=True, exist_ok=True)
    model_zip = LOCAL / 'buffalo_sc.zip'
    download('https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_sc.zip', model_zip)
    with zipfile.ZipFile(model_zip) as archive:
        for entry in archive.infolist():
            if entry.filename.endswith('.onnx'):
                (LOCAL / 'models' / 'buffalo_sc' / Path(entry.filename).name).write_bytes(archive.read(entry))
    rows = []
    for filename, remote, page, credit in ASSETS:
        download('https://upload.wikimedia.org/wikipedia/commons/' + remote, LOCAL / 'images' / filename)
        rows.append({'image': 'images/' + filename,
                     'source': 'https://commons.wikimedia.org/wiki/File:' + page,
                     'credit': credit})
    enrollments = [dict(rows[i], id=f'enroll-{i}', company='ABC'[i], person=['obama', 'biden', 'trump'][i]) for i in range(3)]
    queries = [dict(rows[3], id='registered-other-photo', person='obama', registered=True),
               dict(rows[4], id='unregistered-person', person='bush', registered=False)]
    (LOCAL / 'demo-manifest.json').write_text(json.dumps({'companies': ['A', 'B', 'C'],
        'enrollments': enrollments, 'queries': queries}, indent=2))
    hashes = {str(p.relative_to(LOCAL)): hashlib.sha256(p.read_bytes()).hexdigest()
              for p in list((LOCAL / 'images').glob('*')) + list((LOCAL / 'models' / 'buffalo_sc').glob('*.onnx'))}
    (LOCAL / 'asset-sha256.json').write_text(json.dumps(hashes, indent=2))
    print('Prepared local/demo-manifest.json and local/asset-sha256.json')


if __name__ == '__main__':
    main()
