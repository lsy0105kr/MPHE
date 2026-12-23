"""Structure-aware synthetic occlusion (sunglasses, mask, hat) placed from 5-point face landmarks.

Method A of the plan: solid shapes positioned by the detector's landmarks (left eye, right eye, nose,
left mouth, right mouth). This is the "structure-aware block occlusion" family used, e.g., to build the
OCFR-2022 benchmark from LFW. It is not a photorealistic render (MaskTheFace etc.); limitations noted
in the experiment report. `size` scales the shapes: 'normal' keeps the face detectable, 'large' pushes
toward detection failure.
"""
import cv2
import numpy as np

TYPES = ('sunglasses', 'mask', 'hat')
SCALE = {'normal': 1.0, 'large': 1.35}


def _rot_rect(image, center, w, h, angle, color):
    box = cv2.boxPoints(((float(center[0]), float(center[1])), (float(w), float(h)), float(angle)))
    cv2.fillConvexPoly(image, box.astype(np.int32), color, cv2.LINE_AA)


def occlude(image, kps, kind, size='normal'):
    """Return a copy of `image` with `kind` occlusion drawn from landmarks kps=[Leye,Reye,nose,Lmouth,Rmouth]."""
    le, re, nose, lm, rm = [np.asarray(p, dtype=float) for p in kps]
    eye_d = np.linalg.norm(re - le)
    angle = np.degrees(np.arctan2((re - le)[1], (re - le)[0]))
    s = SCALE[size]
    out = image.copy()
    if kind == 'sunglasses':
        _rot_rect(out, (le + re) / 2, eye_d * 2.3 * s, eye_d * 0.95 * s, angle, (25, 25, 25))
    elif kind == 'mask':
        mouth = (lm + rm) / 2
        mw = np.linalg.norm(rm - lm)
        top = nose * 0.45 + mouth * 0.55               # just under the nose
        chin = mouth + (mouth - nose) * 1.6
        _rot_rect(out, (top + chin) / 2, mw * 2.6 * s, np.linalg.norm(chin - top) * 1.25 * s, angle,
                  (210, 225, 230))
    elif kind == 'hat':
        center = (le + re) / 2 + (le + re - 2 * nose) * 0.55    # above the eyes toward the forehead
        _rot_rect(out, center, eye_d * 2.7 * s, eye_d * 1.2 * s, angle, (40, 40, 60))
    else:
        raise ValueError(f'unknown occlusion {kind}')
    return out


def landmarks(app, image):
    """Largest detected face's 5 landmarks, or None if not exactly one usable detection."""
    faces = app.get(image)
    if not faces:
        return None
    return max(faces, key=lambda f: f.bbox[2] - f.bbox[0]).kps
