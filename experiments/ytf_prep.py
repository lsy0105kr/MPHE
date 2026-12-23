#!/usr/bin/env python3
"""YouTube Faces preparation shared by experiments 5, 6 and 7: pick people, extract their frames, embed.

Steps (each reuses what the previous one left under local/ytf/):
  select   people with >= 2 usable videos (errata removed), seed 0; video A = lowest number, B = next
  extract  one streaming pass over aligned_images_DB.tar.gz, keeping only the chosen videos
  probe    detection success and throughput on 200 random frames, for a few (det_size, border) settings
  embed    the middle 64 frames of every chosen video (--shard i/n to run several processes), then merge

Cache: local/ytf/emb-buffalo_sc.npz with person, video, role (A/B), frame number, status, headpose row
(3 angles as stored), a landmark yaw proxy, and the embedding. No image is written outside local/ytf/.
"""
import argparse
import contextlib
import io
import json
import re
import sys
import tarfile
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
YTF = ROOT / 'local/ytf'
FRAMES = YTF / 'aligned_images_DB'
POSE = YTF / 'headpose_DB'
WINDOW = 64
MIN_FRAMES = 48
MEMBER = re.compile(r'^aligned_images_DB/([^/]+)/(\d+)/aligned_detect_\d+\.(\d+)\.jpg$')


def errata():
    """(person, video) pairs to drop, and people to drop entirely, from YTFErrors.csv."""
    videos, people = set(), set()
    path = YTF / 'YTFErrors.csv'
    if not path.is_file():
        return videos, people
    for line in path.read_text(errors='replace').splitlines()[1:]:
        first = line.split(',')[0].strip().strip('"')
        if not first:
            continue
        m = re.match(r'^(.+?)[/ ]\s*([\d, ]+)$', first)
        if m:   # "Name/3", "Name/3, 5", "Name 0, 3, 4"
            for v in re.findall(r'\d+', m.group(2)):
                videos.add((m.group(1).strip().replace(' ', '_'), int(v)))
        else:   # whole person is unreliable
            people.add(first.replace(' ', '_'))
    return videos, people


def select(n_people):
    from scipy.io import loadmat
    bad_videos, bad_people = errata()
    by_person = {}
    for f in sorted(POSE.glob('headorient_apirun_*.mat')):
        person, video = f.stem[len('headorient_apirun_'):].rsplit('_', 1)
        if person in bad_people or (person, int(video)) in bad_videos:
            continue
        if loadmat(f)['headpose'].shape[1] >= MIN_FRAMES:
            by_person.setdefault(person, []).append(int(video))
    eligible = sorted(p for p, v in by_person.items() if len(v) >= 2)
    rng = np.random.default_rng(0)
    chosen = sorted(rng.choice(eligible, size=min(n_people, len(eligible)), replace=False).tolist())
    half = set(rng.permutation(chosen)[:len(chosen) // 2].tolist())
    plan = [dict(person=p, A=sorted(by_person[p])[0], B=sorted(by_person[p])[1], split='dev' if p in half else 'test')
            for p in chosen]
    out = dict(eligible=len(eligible), chosen=len(chosen), errata_videos=len(bad_videos),
               errata_people=sorted(bad_people), people=plan)
    (YTF / 'selection.json').write_text(json.dumps(out, indent=1))
    print(f"[ytf] eligible {len(eligible)} people, chose {len(chosen)}; errata: {len(bad_videos)} videos, "
          f"{len(bad_people)} people", flush=True)


def extract(archive):
    plan = json.loads((YTF / 'selection.json').read_text())['people']
    want = {(p['person'], str(p[r])) for p in plan for r in 'AB'}
    kept = 0
    start = time.perf_counter()
    with tarfile.open(archive, 'r|gz') as tar:   # one sequential pass, nothing else is read back
        for member in tar:
            m = MEMBER.match(member.name)        # the pattern also keeps paths inside FRAMES
            if not (m and member.isfile() and (m.group(1), m.group(2)) in want):
                continue
            target = YTF / member.name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(tar.extractfile(member).read())
            kept += 1
            if kept % 20000 == 0:
                print(f'[ytf] extracted {kept} frames, {time.perf_counter() - start:.0f}s', flush=True)
    got = {(d.parent.name, d.name) for d in FRAMES.glob('*/*') if d.is_dir()}
    print(f'[ytf] extracted {kept} frames; videos found {len(got & want)}/{len(want)}', flush=True)


def video_frames(person, video):
    """(frame number, path) sorted by frame number."""
    out = []
    for f in (FRAMES / person / str(video)).glob('*.jpg'):
        out.append((int(f.stem.rsplit('.', 1)[1]), f))
    return sorted(out)


def pose_columns(person, video, frames):
    """Headpose (3 angles) per frame number. The mat columns follow the file names in string order (checked
    against a landmark yaw proxy: string order wins over numeric order in 309 of 313 videos). Angles outside
    +-180 are the estimator's failure marker and become NaN. Empty when the counts disagree."""
    from scipy.io import loadmat
    pose = loadmat(POSE / f'headorient_apirun_{person}_{video}.mat')['headpose'].astype(float)
    if pose.shape[1] != len(frames):
        return {}
    pose[:, (np.abs(pose) > 180).any(axis=0)] = np.nan
    order = sorted(frames, key=lambda f: f[1].name)
    return {number: pose[:, j] for j, (number, _) in enumerate(order)}


def repose():
    """Rewrite the headpose columns of the merged cache (no re-embedding)."""
    z = dict(np.load(YTF / 'emb-buffalo_sc.npz', allow_pickle=True))
    cache = {}
    for i, (person, video, number) in enumerate(zip(z['person'], z['video'], z['frame'])):
        key = (str(person), int(video))
        if key not in cache:
            cache[key] = pose_columns(*key, video_frames(*key))
        z['pose'][i] = cache[key].get(int(number), np.full(3, np.nan))
        z['pose_matched'][i] = bool(cache[key])
    np.savez(YTF / 'emb-buffalo_sc.npz', **z)
    print(f"[ytf] repose: {np.isfinite(z['pose']).all(axis=1).mean() * 100:.1f}% of frames have headpose", flush=True)


def window(frames):
    if len(frames) <= WINDOW:
        return 0, frames
    lo = (len(frames) - WINDOW) // 2
    return lo, frames[lo:lo + WINDOW]


def make_app(det_size):
    sys.path.insert(0, str(ROOT / 'scripts'))
    import datasets
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        app = datasets.Embedder(ROOT / 'local', 'buffalo_sc').app
        app.prepare(ctx_id=-1, det_thresh=0.5, det_size=(det_size, det_size))
    return app


def embed_image(app, path, border):
    """(unit embedding, yaw proxy, roll in degrees) or a failure reason. Same rule as the repo: exactly one face."""
    import cv2
    image = cv2.imdecode(np.frombuffer(path.read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        return 'decode_fail'
    if border:
        b = int(border * max(image.shape[:2]))
        image = cv2.copyMakeBorder(image, b, b, b, b, cv2.BORDER_CONSTANT, value=(0, 0, 0))
    faces = app.get(image)
    if len(faces) != 1:
        return 'no_face' if not faces else 'multi_face'
    v = np.asarray(faces[0].embedding, dtype=np.float64)
    norm = np.linalg.norm(v)
    if not np.isfinite(norm) or norm <= 1e-12:
        return 'invalid'
    k = faces[0].kps   # [left eye, right eye, nose, left mouth, right mouth]
    eye_mid, eye_dist = (k[0] + k[1]) / 2, np.linalg.norm(k[1] - k[0])
    proxy = float((k[2][0] - eye_mid[0]) / max(eye_dist, 1e-6))   # nose offset: sign and size follow yaw
    roll = float(np.degrees(np.arctan2(k[1][1] - k[0][1], k[1][0] - k[0][0])))   # eye-line angle
    return (v / norm).astype(np.float32), proxy, roll


def probe():
    plan = json.loads((YTF / 'selection.json').read_text())['people']
    rng = np.random.default_rng(1)
    pool = [f for p in plan for r in 'AB' for _, f in window(video_frames(p['person'], p[r]))[1]]
    sample = [pool[i] for i in rng.choice(len(pool), size=200, replace=False)]
    import cv2
    shape = cv2.imdecode(np.frombuffer(sample[0].read_bytes(), np.uint8), cv2.IMREAD_COLOR).shape
    rows = []
    for det in (640, 320):
        app = make_app(det)
        for border in (0.0, 0.25):
            t = time.perf_counter()
            ok = sum(not isinstance(embed_image(app, f, border), str) for f in sample)
            rows.append(dict(det_size=det, border=border, ok=ok, total=len(sample),
                             fps=len(sample) / (time.perf_counter() - t)))
            print(f'[ytf] probe {rows[-1]}', flush=True)
    (YTF / 'probe.json').write_text(json.dumps(dict(image_shape=shape, frames_in_windows=len(pool), rows=rows), indent=1))


def embed(det, border, shard, shards):
    plan = json.loads((YTF / 'selection.json').read_text())['people']
    app = make_app(det)
    rec = dict(person=[], video=[], role=[], frame=[], status=[], pose=[], proxy=[], roll=[], emb=[], pose_matched=[])
    start = time.perf_counter()
    done = 0
    for i, p in enumerate(plan):
        if i % shards != shard:
            continue
        for role in 'AB':
            frames = video_frames(p['person'], p[role])
            pose = pose_columns(p['person'], p[role], frames)
            matched = bool(pose)
            lo, win = window(frames)
            for j, (number, path) in enumerate(win):
                r = embed_image(app, path, border)
                ok = not isinstance(r, str)
                rec['person'].append(p['person']); rec['video'].append(p[role]); rec['role'].append(role)
                rec['frame'].append(number); rec['status'].append('ok' if ok else r)
                rec['pose'].append(pose.get(number, np.full(3, np.nan)))
                rec['pose_matched'].append(matched)
                rec['proxy'].append(r[1] if ok else np.nan)
                rec['roll'].append(r[2] if ok else np.nan)
                rec['emb'].append(r[0] if ok else np.zeros(512, np.float32))
                done += 1
        if (i // shards) % 20 == 0:
            print(f'[ytf] shard {shard}: person {i}/{len(plan)}, {done} frames, '
                  f'{done / (time.perf_counter() - start):.1f} fps', flush=True)
    np.savez(YTF / f'emb-part-{shard}.npz', **{k: np.array(v) for k, v in rec.items()})
    print(f'[ytf] shard {shard} done: {done} frames', flush=True)


def merge(shards, det, border):
    parts = [np.load(YTF / f'emb-part-{s}.npz') for s in range(shards)]
    data = {k: np.concatenate([p[k] for p in parts]) for k in parts[0].files}
    np.savez(YTF / 'emb-buffalo_sc.npz', det_size=det, border=border, **data)
    ok = data['status'] == 'ok'
    print(f"[ytf] merged {len(ok)} frames, ok {int(ok.sum())} ({ok.mean() * 100:.1f}%), "
          f"headpose matched {data['pose_matched'].mean() * 100:.1f}%", flush=True)
    for s in range(shards):
        (YTF / f'emb-part-{s}.npz').unlink()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('step', choices=['select', 'extract', 'probe', 'embed', 'merge', 'repose'])
    ap.add_argument('--people', type=int, default=400)
    ap.add_argument('--archive')
    ap.add_argument('--det', type=int, default=640)
    ap.add_argument('--border', type=float, default=0.0)
    ap.add_argument('--shard', default='0/1')
    a = ap.parse_args()
    shard, shards = map(int, a.shard.split('/'))
    if a.step == 'select':
        select(a.people)
    elif a.step == 'extract':
        extract(a.archive)
    elif a.step == 'probe':
        probe()
    elif a.step == 'repose':
        repose()
    elif a.step == 'embed':
        embed(a.det, a.border, shard, shards)
    else:
        merge(shards, a.det, a.border)


if __name__ == '__main__':
    main()
