"""Faces in a photo, and the models that find them and tell them apart.

Only this module and bodies.py know how to use a model. People and People Coverage use the
entry CURRENT. Looking for crops and for brighter versions only has to know where faces are,
so it uses FINDER, which doesn't describe them. To use other models, add an entry and make it
one of these: grouping, saved data and the page work with any entry.
"""

import base64
import threading
from dataclasses import dataclass, replace
from typing import Callable, Optional, Tuple

import cv2
import numpy as np

from . import images
from .export import upright_in_srgb
from .models import OPENCV_ZOO, ModelFile


@dataclass(frozen=True)
class Face:
    """Where a face is, as fractions of the upright photo, and what it is like."""
    box: Tuple[float, ...]               # left, top, width, height
    landmarks: Tuple[float, ...]         # x, y of both eyes, the nose and both mouth corners
    pixels: int                          # the shorter side of the box in the full-size photo
    confidence: float
    # 32-bit floats, of length 1. None if the model only finds faces.
    vector: Optional[np.ndarray] = None

    @property
    def cut_off(self):
        """Whether it reaches the edge of the photo, so that a part is probably missing."""
        left, top, width, height = self.box
        return (min(left, 1 - left - width) <= _AT_EDGE * width
                or min(top, 1 - top - height) <= _AT_EDGE * height)


# The box of a face that is cut off can end just before the edge. As a part of its size.
_AT_EDGE = 0.05


@dataclass(frozen=True)
class Entry:
    """A set of models that belong together, and the limits that suit them.

    `load` gets {file name: content} and returns the loaded model: a function that
    takes the upright pixels of a photo (BGR) and returns its Faces. Several threads
    can call it at once."""
    id: str
    version: int                         # raise it if the same photo would give other faces
    files: Tuple[ModelFile, ...]
    load: Callable
    smallest: int                        # smaller faces (in pixels) don't count
    # Only for models that tell faces apart: from which similarity on two faces are one
    # person, and what the user can choose.
    alike: Optional[float] = None
    alike_range: Optional[Tuple[float, float]] = None
    name: str = 'people recognition'
    install: str = 'python -m curator models install people'

    @property
    def step(self):
        """The name of the measurement, so that models never share their data."""
        return (STEP_PREFIX if self.alike else FOUND_PREFIX) + self.id

    @property
    def sharpness_step(self):
        """How sharp the faces are is another measurement, of the faces that this
        version of the models found."""
        return self.step + ':sharpness'

    @property
    def sharpness_version(self):
        return self.version * 1000 + _SHARPNESS_VERSION

    @property
    def lightness_step(self):
        """How light the faces are, compared with the rest of the photo."""
        return self.step + ':lightness'

    @property
    def lightness_version(self):
        return self.version * 1000 + _LIGHTNESS_VERSION


STEP_PREFIX = 'faces:'         # `models remove people` deletes every such measurement
# What was only measured for suggestions in Finish. `models remove crops` deletes it, too.
FOUND_PREFIX = STEP_PREFIX + 'found:'


# --------------------------------------------------------------------------- #
#  Measuring
# --------------------------------------------------------------------------- #
def measuring(model):
    """The function that measure() needs to find the faces in a photo."""
    def find(path):
        bgr = images.imread_bgr(str(path), reduced=False)     # distant faces need every pixel
        if bgr is None:
            return None, False
        return [_to_saved(face) for face in model(bgr)], True
    return find


def _to_saved(face):
    values = {'box': [round(float(v), 6) for v in face.box],
              'landmarks': [round(float(v), 6) for v in face.landmarks],
              'pixels': int(face.pixels), 'confidence': round(float(face.confidence), 4)}
    if face.vector is not None:
        vector = np.asarray(face.vector, '<f4').tobytes()
        values['vector'] = base64.b64encode(vector).decode()
    return values


def from_saved(values):
    """The Faces in what was measured for a photo."""
    return [Face(tuple(v['box']), tuple(v['landmarks']), v['pixels'], v['confidence'],
                 np.frombuffer(base64.b64decode(v['vector']), '<f4') if 'vector' in v else None)
            for v in values]


# --------------------------------------------------------------------------- #
#  How sharp a face is
# --------------------------------------------------------------------------- #
_SHARPNESS_VERSION = 2         # raise it if the same face would get another value
# Small enough to average out the noise of dark photos, which looks like detail.
_SHORT_SIDE = 40

# From this value on, a face is sharp enough to show a person. It belongs to
# sharpness(), whatever the model.
SHARP_ENOUGH = 150.0


def sharpness(gray, face):
    """The contrast-normalised sharpness of a face in the grey values of the full-size
    photo. Large faces are reduced to one size, so that near and distant ones are
    comparable, and a small one isn't enlarged, which would blur it."""
    height, width = gray.shape
    left, top, w, h = face.box
    x, y = min(round(left * width), width - 1), min(round(top * height), height - 1)
    part = gray[y:max(y + 1, round((top + h) * height)), x:max(x + 1, round((left + w) * width))]
    scale = _SHORT_SIDE / min(part.shape)
    if scale < 1:
        size = max(1, round(part.shape[1] * scale)), max(1, round(part.shape[0] * scale))
        part = cv2.resize(part, size, interpolation=cv2.INTER_AREA)
    if min(part.shape) < 3:
        return 0.0
    # Like sharpness_score(), but without the pixels at the edge: they have no neighbours
    # on one side, which counts as detail, and there are many of them in a small picture.
    detail = cv2.Laplacian(part, cv2.CV_64F)[1:-1, 1:-1]
    return float(detail.var() / (part.astype(np.float64).var() + 1e-6) * 1000)


def measuring_sharpness(those):
    """The function that measure() needs for the sharpness of `those` faces, which
    were found in the photo. It returns a number for each, in the same order."""
    def values(path):
        if not those:
            return [], True                  # nothing to look at
        bgr = images.imread_bgr(str(path), reduced=False)
        if bgr is None:
            return None, False
        gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        return [round(sharpness(gray, face), 1) for face in those], True
    return values


# --------------------------------------------------------------------------- #
#  How light a face is
# --------------------------------------------------------------------------- #
_LIGHTNESS_VERSION = 1         # raise it if the same photo would get other values
_LONG_EDGE = 1600              # pixels; enough, because only medians are needed

# The middle of a face, without hair and background, as parts of its box.
_MIDDLE = (0.2, 0.25, 0.8, 0.85)           # left, top, right, bottom
# What belongs to somebody rather than to the rest of the photo: more than the box.
_SOMEBODY = (-0.2, -0.3, 1.2, 1.2)


def lightness(values, those):
    """How light faces are, and the rest of the photo without `those` faces, from the
    lightness (0 to 100) of each pixel. The rest is None if there is nothing else."""
    height, width = values.shape

    def part(face, sides):
        left, top, w, h = face.box
        x1, x2 = ((left + sides[i] * w) * width for i in (0, 2))
        y1, y2 = ((top + sides[i] * h) * height for i in (1, 3))
        x, y = min(max(0, int(x1)), width - 1), min(max(0, int(y1)), height - 1)
        return slice(y, max(y, int(y2)) + 1), slice(x, max(x, int(x2)) + 1)
    rest = np.ones(values.shape, bool)
    for face in those:
        rest[part(face, _SOMEBODY)] = False
    return {'faces': [round(float(np.median(values[part(face, _MIDDLE)])), 2) for face in those],
            'rest': round(float(np.median(values[rest])), 2) if rest.any() else None}


def measuring_lightness(those):
    """The function that measure() needs for the lightness of `those` faces, which were found
    in the photo, with the colours that an export has."""
    def values(path):
        if not images.is_read_upright(path):     # the faces would be somewhere else
            return {'faces': [], 'rest': None}, True
        rgb = np.asarray(upright_in_srgb(path, _LONG_EDGE)).astype(np.float32) / 255
        return lightness(cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)[:, :, 0], those), True
    return values


# --------------------------------------------------------------------------- #
#  YuNet finds faces, SFace tells them apart
# --------------------------------------------------------------------------- #
# YuNet finds faces of about 10 to 300 pixels. The large size is for groups in the
# distance, the small one for close-ups.
_LONG_EDGES = (2048, 640)
_CONFIDENCE, _OVERLAP = 0.9, 0.3         # OpenCV's defaults for YuNet

# Where SFace expects the landmarks in its input of 112 x 112 pixels.
_INPUT = 112
_POSITIONS = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366],
                       [41.5493, 92.3655], [70.7299, 92.2041]])


def merged(rows):
    """Those of the detected faces (x, y, width, height, ..., confidence) that no
    more confident one overlaps."""
    kept = []
    for row in sorted(rows, key=lambda r: -r[-1]):
        if all(_overlap(row, other) <= _OVERLAP for other in kept):
            kept.append(row)
    return kept


def _overlap(a, b):
    """The common area of two boxes, as a part of the area of both together."""
    width = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    height = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    return width * height / (a[2] * a[3] + b[2] * b[3] - width * height)


def visible_box(row, width, height):
    """The part of a detected box (in pixels) that is in the photo, or None."""
    left, top = max(0.0, row[0]), max(0.0, row[1])
    right, bottom = min(width, row[0] + row[2]), min(height, row[1] + row[3])
    return (left, top, right - left, bottom - top) if right > left and bottom > top else None


def _alignment(landmarks):
    """The turn, scale and shift that bring the landmarks closest to where SFace
    expects them (Umeyama's method, as in OpenCV's FaceRecognizerSF)."""
    source_mean, target_mean = landmarks.mean(axis=0), _POSITIONS.mean(axis=0)
    source, target = landmarks - source_mean, _POSITIONS - target_mean
    covariance = target.T @ source / len(source)
    u, scales, vt = np.linalg.svd(covariance)
    signs = np.array([1.0, -1.0 if np.linalg.det(covariance) < 0 else 1.0])
    turn = u @ np.diag(signs) @ vt
    scale = (scales * signs).sum() / max(source.var(axis=0).sum(), 1e-12)
    return np.column_stack([scale * turn, target_mean - scale * turn @ source_mean])


# The models are loaded from memory: OpenCV can't open paths with accents on Windows, and
# this way it only gets the content that was checked. FaceRecognizerSF can't do that. Each
# keeps the size of the photo or the current face between calls, so it has a lock.
class _YuNet:
    def __init__(self, contents):
        self._detector = cv2.FaceDetectorYN.create(
            'onnx', np.frombuffer(contents[_YUNET.name], np.uint8), np.empty(0, np.uint8),
            (320, 320), _CONFIDENCE, _OVERLAP)
        self._lock = threading.Lock()

    def __call__(self, bgr):
        return [face for face, _ in self.with_landmarks(bgr)]

    def with_landmarks(self, bgr):
        """[(a face without a description, its landmarks in pixels)]"""
        with self._lock:
            rows = merged(self._detected(bgr))
        height, width = bgr.shape[:2]
        faces = []
        for row in rows:
            box = visible_box(row, width, height)
            if box is None:
                continue
            landmarks = row[4:14].reshape(5, 2)
            faces.append((Face(
                box=(box[0] / width, box[1] / height, box[2] / width, box[3] / height),
                landmarks=tuple((landmarks / (width, height)).ravel()),
                pixels=int(min(box[2:])), confidence=row[14]), landmarks))
        return faces

    def _detected(self, bgr):
        """Rows of 15 numbers, in pixels of the photo."""
        height, width = bgr.shape[:2]
        rows = []
        # A photo is never enlarged, so a small one is searched only once.
        for edge in sorted({min(edge, max(width, height)) for edge in _LONG_EDGES}):
            scale = edge / max(width, height)
            size = max(1, round(width * scale)), max(1, round(height * scale))
            small = bgr if scale == 1 else cv2.resize(bgr, size, interpolation=cv2.INTER_AREA)
            self._detector.setInputSize(size)
            _, found = self._detector.detect(small)
            if found is not None:
                found = found.astype(float)
                found[:, 0:14:2] *= width / size[0]
                found[:, 1:14:2] *= height / size[1]
                rows.extend(found[np.isfinite(found).all(axis=1)])
        return rows


class _YuNetSFace:
    def __init__(self, contents):
        self._finder = _YuNet(contents)
        self._recogniser = cv2.dnn.readNetFromONNX(np.frombuffer(contents[_SFACE.name], np.uint8))
        self._lock = threading.Lock()

    def __call__(self, bgr):
        found = self._finder.with_landmarks(bgr)
        with self._lock:
            return [replace(face, vector=self._vector(bgr, landmarks))
                    for face, landmarks in found]

    def _vector(self, bgr, landmarks):
        face = cv2.warpAffine(bgr, _alignment(landmarks), (_INPUT, _INPUT))
        self._recogniser.setInput(cv2.dnn.blobFromImage(face, swapRB=True))
        vector = self._recogniser.forward().ravel().astype(np.float32)
        return vector / max(float(np.linalg.norm(vector)), 1e-12)


_YUNET = ModelFile(
    name='face_detection_yunet_2026may.onnx', title='YuNet, which finds faces',
    url=OPENCV_ZOO + 'face_detection_yunet/face_detection_yunet_2026may.onnx',
    size=229738, sha256='ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0',
    licence='MIT', included=True)
_SFACE = ModelFile(
    name='face_recognition_sface_2021dec.onnx', title='SFace, which tells people apart',
    url=OPENCV_ZOO + 'face_recognition_sface/face_recognition_sface_2021dec.onnx',
    size=38696353, sha256='0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79',
    licence='Apache 2.0')

# Both find the same faces, so what one of them saved about where these are is as good as
# what the other one would.
_SMALLEST = 40
YUNET = Entry(
    id='yunet-2026may', version=2, files=(_YUNET,), load=_YuNet, smallest=_SMALLEST,
    name='the model that finds faces')
YUNET_SFACE = Entry(
    id='yunet-2026may+sface-2021dec', version=2, files=(_YUNET, _SFACE), load=_YuNetSFace,
    smallest=_SMALLEST,
    # OpenCV gives 0.363. Stricter, because two merged people are worse than one
    # person split in two.
    alike=0.40, alike_range=(0.30, 0.60))

FINDER = YUNET
CURRENT = YUNET_SFACE
