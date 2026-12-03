#!/usr/bin/env python3
"""Local research only: images -> detected/aligned, normalized ArcFace embeddings."""
import argparse
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys


def validate_manifest(data, base):
    companies = data['companies']
    if not 2 <= len(companies) <= 4 or len(set(companies)) != len(companies):
        raise ValueError('companies must contain 2..4 unique IDs')
    if any(not isinstance(c, str) or not c for c in companies):
        raise ValueError('company IDs must be nonempty strings')
    enrolled = data['enrollments']
    queries = data['queries']
    if not enrolled or not queries:
        raise ValueError('enrollments and queries must be nonempty')
    ids, registrations = set(), {}
    for row in enrolled + queries:
        if not isinstance(row['id'], str) or not row['id'] or row['id'] in ids:
            raise ValueError('duplicate/empty entry id')
        ids.add(row['id'])
        if not isinstance(row['person'], str) or not row['person']:
            raise ValueError('person must be a nonempty identity label')
        if not row.get('source'):
            raise ValueError(f"{row['image']}: source/usage permission is required")
        path = (base / row['image']).resolve()
        if not path.is_file():
            raise ValueError(f'{path}: image file does not exist')
        row['_path'] = path
        row['_sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
    for row in enrolled:
        if row['company'] not in companies:
            raise ValueError(f"{row['image']}: unknown company {row['company']}")
        registrations.setdefault(row['person'], []).append(row)
    hashes = {r['_sha256'] for r in enrolled}
    for row in queries:
        if type(row['registered']) is not bool:
            raise ValueError('registered must be boolean')
        if row['registered'] != (row['person'] in registrations):
            raise ValueError(f"{row['image']}: identity/registered label conflicts with enrollment list")
        if row['_sha256'] in hashes:
            raise ValueError(f"{row['image']}: query must use a different image from all enrollments")
    if not any(q['registered'] for q in queries) or not any(not q['registered'] for q in queries):
        raise ValueError('provide both a registered (different photo) and an unregistered person query')
    return data


def extract(data, model_root, model):
    import cv2
    import numpy as np
    import onnxruntime as ort
    from insightface.app import FaceAnalysis
    # Refuse implicit downloads: prepare the official model pack explicitly.
    model_dir = model_root / 'models' / model
    if not model_dir.is_dir() or not list(model_dir.glob('*.onnx')):
        raise ValueError(f'{model_dir}: unpack official model pack here first')
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    opts.inter_op_num_threads = 1
    app = FaceAnalysis(name=model, root=str(model_root),
                       allowed_modules=['detection', 'recognition'],
                       providers=['CPUExecutionProvider'], sess_options=opts)
    app.prepare(ctx_id=-1, det_thresh=0.5, det_size=(640, 640))
    if 'recognition' not in app.models:
        raise ValueError('model pack lacks an ArcFace recognition model')
    output = {'schema': 'mphe-embeddings-v1', 'source_kind': 'arcface',
              'companies': data['companies'], 'model': model,
              'model_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                               for p in sorted(model_dir.glob('*.onnx'))},
              'versions': {p: importlib.metadata.version(p) for p in
                           ['numpy', 'insightface', 'onnxruntime', 'onnx', 'opencv-python-headless']},
              'enrollments': [], 'queries': []}
    for section in ['enrollments', 'queries']:
        for row in data[section]:
            path = row['_path']
            image = cv2.imread(str(path))
            if image is None:
                raise ValueError(f'{path}: cannot decode image')
            faces = app.get(image)  # max_num=0: never silently choose the largest face
            if len(faces) != 1:
                raise ValueError(f'{path}: expected exactly one face, detected {len(faces)}')
            # InsightFace recognition.get uses five-point norm_crop alignment.
            v = np.asarray(faces[0].embedding, dtype=np.float64)
            if v.shape != (512,) or not np.isfinite(v).all():
                raise ValueError(f'{path}: invalid embedding dimension or nonfinite values')
            norm = np.linalg.norm(v)
            if not np.isfinite(norm) or norm <= 1e-12:
                raise ValueError(f'{path}: invalid embedding norm {norm}')
            result = {k: v for k, v in row.items() if not k.startswith('_')}
            result['image_sha256'] = row['_sha256']
            result['values'] = (v / norm).tolist()
            output[section].append(result)
            print(f'{path}: one face, aligned, normalized 512D', file=sys.stderr)
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--model-root', type=Path, default=Path('local'))
    parser.add_argument('--model', choices=['buffalo_sc', 'buffalo_l'], default='buffalo_sc')
    args = parser.parse_args()
    # Refuse overwrite so a failed extraction cannot be confused with a new run.
    if args.output.exists():
        raise ValueError(f'{args.output}: already exists; choose a fresh output path')
    data = validate_manifest(json.loads(args.manifest.read_text()), args.manifest.resolve().parent)
    output = extract(data, args.model_root.resolve(), args.model)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as f:
        json.dump(output, f, allow_nan=False)
    print(f'Wrote {args.output}', file=sys.stderr)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, TypeError, OSError) as e:
        sys.exit(f'Embedding failed: {e}')
