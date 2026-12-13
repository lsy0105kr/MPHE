"""Test datasets for the demo menu: LFW identities and the SOR lab member page. Local research use only.

Everything is read from or written to the Git-ignored ``local/`` folder.
"""
import html
import json
from pathlib import Path
import re
import urllib.request

SOR_URL = 'https://sor.snu.ac.kr/board/Students'
LFW_HINT = ('LFW is not downloaded. Run: mkdir -p local/lfw && curl -L -o local/lfw/lfw.tgz '
            'https://ndownloader.figshare.com/files/5976018 && tar xzf local/lfw/lfw.tgz -C local/lfw')


def lfw_people(root):
    """[(person label, first image path)] in a stable order, one image per identity."""
    folder = Path(root) / 'lfw'
    if not folder.is_dir():
        raise ValueError(LFW_HINT)
    people = []
    for person in sorted(folder.iterdir()):
        images = sorted(person.glob('*.jpg'))
        if images:
            people.append((person.name.replace('_', ' '), images[0]))
    return people


def parse_sor(page):
    """[(team id, team name, member name, image url)] from the Students gallery page."""
    members = []
    for box in page.split('class="gallery-box"')[1:]:
        team = re.search(r'category_id=(\d+)"><!--\s*<span[^>]*>([^<]*)</span>', box)
        image = re.search(r'<img src="([^"]+)" alt="([^"]*)"', box)
        if team and image:
            members.append((int(team.group(1)), html.unescape(team.group(2)).strip(),
                            html.unescape(image.group(2)).strip(), image.group(1)))
    return members


def _get(url):
    request = urllib.request.Request(url.replace('http://', 'https://'), headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def sor_members(root, fetch=True):
    """[{name, team_id, team, file}] sorted by team; downloads the page and photos once if missing."""
    root = Path(root)
    manifest = root / 'manifest.json'
    if not manifest.is_file():
        if not fetch:
            return []
        root.mkdir(parents=True, exist_ok=True)
        rows = []
        for team_id, team, name, url in parse_sor(_get(SOR_URL).decode('utf-8', 'replace')):
            filename = Path(url).name
            target = root / filename
            if not target.is_file():
                target.write_bytes(_get(url))
            rows.append(dict(name=name, team_id=team_id, team=team, file=filename))
        if not rows:
            raise ValueError('No members found on the SOR Students page')
        manifest.write_text(json.dumps(dict(source=SOR_URL, members=rows), ensure_ascii=False, indent=2))
    rows = json.loads(manifest.read_text())['members']
    return sorted(rows, key=lambda r: (r['team_id'], r['name']))


def sor_team_companies(members, companies):
    """Team -> company by team id order (wraps around when there are fewer companies than teams)."""
    teams = sorted({(m['team_id'], m['team']) for m in members})
    return {team_id: companies[index % len(companies)] for index, (team_id, _) in enumerate(teams)}


class Embedder:
    """One loaded face model reused for bulk enrollment (same detector, alignment and normalization as extract())."""

    def __init__(self, model_root, model):
        import onnxruntime as ort
        from insightface.app import FaceAnalysis
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.app = FaceAnalysis(name=model, root=str(model_root), allowed_modules=['detection', 'recognition'],
                                providers=['CPUExecutionProvider'], sess_options=options)
        self.app.prepare(ctx_id=-1, det_thresh=0.5, det_size=(640, 640))

    def embed(self, raw):
        """(unit 512D list, JPEG bytes) or raises ValueError (undecodable, or not exactly one face)."""
        import cv2
        import numpy as np
        image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError('cannot decode image')
        faces = self.app.get(image)
        if len(faces) != 1:
            raise ValueError(f'expected exactly one face, detected {len(faces)}')
        vector = np.asarray(faces[0].embedding, dtype=np.float64)
        norm = np.linalg.norm(vector)
        if vector.shape != (512,) or not np.isfinite(vector).all() or not np.isfinite(norm) or norm <= 1e-12:
            raise ValueError('invalid embedding')
        jpeg = raw if raw[:2] == b'\xff\xd8' else cv2.imencode('.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, 95])[1].tobytes()
        return (vector / norm).tolist(), jpeg
