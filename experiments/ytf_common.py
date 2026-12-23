"""Shared data and scoring for the YouTube Faces experiments (5, 6, 7).

All three read the same cache (local/ytf/emb-buffalo_sc.npz), the same people, videos A/B, 64-frame
windows and dev/test split, so their numbers can be put side by side.
"""
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
YTF = ROOT / 'local/ytf'
THETAS = [0.231, 0.293, 0.359]
GATE_THETA = 0.293
M = 16   # frames per burst


def load():
    z = np.load(YTF / 'emb-buffalo_sc.npz', allow_pickle=True)
    sel = json.loads((YTF / 'selection.json').read_text())
    d = {k: z[k] for k in ('person', 'video', 'role', 'frame', 'status', 'pose', 'proxy', 'roll', 'emb', 'pose_matched')}
    d['person'] = d['person'].astype(str); d['role'] = d['role'].astype(str)
    d['ok'] = d['status'].astype(str) == 'ok'
    d['emb'] = d['emb'].astype(np.float64)
    people = [p['person'] for p in sel['people']]
    d['people'] = people
    d['split'] = {p['person']: p['split'] for p in sel['people']}
    d['settings'] = dict(det_size=int(z['det_size']), border=float(z['border']), chosen=sel['chosen'],
                         eligible=sel['eligible'])

    # Which headpose row is yaw / roll: the row that follows the landmark proxies. Pitch is the remaining one.
    have = d['ok'] & d['pose_matched'] & np.isfinite(d['pose']).all(axis=1)
    corr_yaw = [abs(np.corrcoef(d['pose'][have, r], d['proxy'][have])[0, 1]) for r in range(3)]
    corr_roll = [abs(np.corrcoef(d['pose'][have, r], d['roll'][have])[0, 1]) for r in range(3)]
    yaw_row = int(np.argmax(corr_yaw))
    roll_row = int(np.argmax([c if r != yaw_row else -1 for r, c in enumerate(corr_roll)]))
    pitch_row = 3 - yaw_row - roll_row
    d['yaw'] = np.where(have, np.abs(d['pose'][:, yaw_row]), np.nan)
    d['pitch'] = np.where(have, np.abs(d['pose'][:, pitch_row]), np.nan)
    d['pose_info'] = dict(yaw_row=yaw_row, pitch_row=pitch_row, roll_row=roll_row,
                          corr_yaw=[float(c) for c in corr_yaw], corr_roll=[float(c) for c in corr_roll],
                          frames_with_pose=float(have.mean()))

    # Templates. E1: most frontal ok frame of video A (first ok frame without headpose). E2: first LFW photo.
    index = {(p, r): np.where((d['person'] == p) & (d['role'] == r))[0] for p in people for r in 'AB'}
    d['index'] = index
    e1_row, E1 = {}, {}
    for p in people:
        rows = index[p, 'A'][d['ok'][index[p, 'A']]]
        if len(rows) == 0:
            continue
        yaw = d['yaw'][rows]
        e1_row[p] = int(rows[np.nanargmin(yaw)]) if np.isfinite(yaw).any() else int(rows[0])
        E1[p] = d['emb'][e1_row[p]]
    lfw = np.load(ROOT / 'local/lfw-all-buffalo_sc.npz', allow_pickle=True)
    E2 = {}
    for name, status, vec in zip(lfw['names'].astype(str), lfw['status'].astype(str), lfw['embeddings']):
        if name in d['split'] and name not in E2 and status == 'ok':   # paths are sorted: first ok photo
            E2[name] = vec.astype(np.float64)
    d['e1_row'], d['E1'], d['E2'] = e1_row, E1, E2
    return d


def template_matrix(d, kind, people):
    """(names kept, matrix) for people that have this template."""
    t = d[kind]
    kept = [p for p in people if p in t]
    return kept, np.array([t[p] for p in kept])


def windows(d, stride):
    """Bursts from video B's 64-frame window: stride 1 gives 4 windows of 16, stride 4 gives 1."""
    out = []
    for p in d['people']:
        rows = d['index'][p, 'B']
        starts = [0, 16, 32, 48] if stride == 1 else [0]
        for s in starts:
            w = rows[s:s + M * stride:stride]
            good = w[d['ok'][w]] if len(w) else w
            if len(good) < 8:   # too few detected frames: drop the window
                continue
            out.append(dict(person=p, rows=good, m=len(good), first_yaw=float(d['yaw'][w[0]])))
    return out


def rule_scores(d, wins, T):
    """For each window and template: one statistic per rule, to be compared with theta.

    k-of-m (count of frame scores >= theta is at least k) is the same as "k-th largest frame score >= theta",
    so max is k=1, min is k=m, majority is k=floor(m/2)+1. Windows with fewer than k frames fail k-of-m.
    """
    W, P = len(wins), len(T)
    kth = np.full((M, W, P), -np.inf)
    out = {name: np.zeros((W, P)) for name in ('single', 'max', 'min', 'majority', 'mean_score', 'mean_embedding')}
    norms = np.zeros(W)
    for i, w in enumerate(wins):
        Q = d['emb'][w['rows']]
        S = Q @ T.T                                # m x P frame scores
        srt = -np.sort(-S, axis=0)                 # descending over frames
        kth[:w['m'], i] = srt
        out['single'][i] = S[0]
        out['max'][i], out['min'][i] = srt[0], srt[-1]
        out['majority'][i] = srt[w['m'] // 2]      # k = floor(m/2)+1, zero-based
        out['mean_score'][i] = S.mean(axis=0)
        qbar = Q.mean(axis=0)
        norms[i] = np.linalg.norm(qbar)
        out['mean_embedding'][i] = (qbar / norms[i]) @ T.T
    for k in range(1, M + 1):
        out[f'k{k}'] = kth[k - 1]
    return out, norms


def genuine_impostor(score, wins, names):
    """Split a [windows, templates] score matrix into genuine (own template) and impostor entries."""
    col = {p: j for j, p in enumerate(names)}
    own = np.array([col.get(w['person'], -1) for w in wins])
    has = own >= 0
    gen = score[np.where(has)[0], own[has]]
    mask = np.ones(score.shape, bool)
    mask[np.where(has)[0], own[has]] = False
    return gen, score[mask], has


def theta_at_fmr(impostor, fmr):
    """Threshold letting at most fmr of the impostor scores pass; None when the denominator is too small."""
    k = int(np.floor(fmr * len(impostor)))
    if k < 1:
        return None
    top = np.sort(impostor)[::-1]
    return float((top[k - 1] + top[k]) / 2)


def rate(x, theta, below):
    """FNMR (below=True: share of genuine < theta) or FMR (share of impostor >= theta), with the denominator."""
    if len(x) == 0 or theta is None:
        return None
    n = int((x < theta).sum() if below else (x >= theta).sum())
    return dict(rate=n / len(x), count=n, total=int(len(x)))


def fmt(r):
    if r is None:
        return 'n/a'
    if r['count'] == 0:
        return f"0/{r['total']} (<= {3 / r['total']:.1e})"   # rule of 3
    if r['rate'] < 1e-3:
        return f"{r['rate']:.1e} ({r['count']}/{r['total']})"
    return f"{r['rate'] * 100:.2f}% ({r['count']}/{r['total']})"
