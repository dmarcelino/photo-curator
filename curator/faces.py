"""Faces in a photo, and the models that find them and tell them apart.

The only module that knows the models. To use other ones, add an entry and make
it CURRENT: grouping, saved data and the page work with any entry.
"""

import base64
import threading
from dataclasses import dataclass
from typing import Callable, Tuple

import cv2
import numpy as np

from . import images


@dataclass(frozen=True)
class Face:
    """Where a face is, as fractions of the upright photo, and what it is like."""
    box: Tuple[float, ...]               # left, top, width, height
    landmarks: Tuple[float, ...]         # x, y of both eyes, the nose and both mouth corners
    pixels: int                          # the shorter side of the box in the full-size photo
    confidence: float
    vector: np.ndarray                   # 32-bit floats, of length 1

    @property
    def cut_off(self):
        """Whether it reaches the edge of the photo, so that a part is probably missing."""
        left, top, width, height = self.box
        return (min(left, 1 - left - width) <= _AT_EDGE * width
                or min(top, 1 - top - height) <= _AT_EDGE * height)


# The box of a face that is cut off can end just before the edge. As a part of its size.
_AT_EDGE = 0.05


@dataclass(frozen=True)
class ModelFile:
    name: str
    title: str                           # for people
    url: str
    size: int
    sha256: str
    licence: str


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
    alike: float                         # from this similarity on, two faces are one person
    alike_range: Tuple[float, float]     # what the user can choose
    smallest: int                        # smaller faces (in pixels) are not compared

    @property
    def step(self):
        """The name of the measurement, so that models never share their data."""
        return STEP_PREFIX + self.id

    @property
    def sharpness_step(self):
        """How sharp the faces are is another measurement, of the faces that this
        version of the models found."""
        return self.step + ':sharpness'

    @property
    def sharpness_version(self):
        return self.version * 1000 + _SHARPNESS_VERSION


STEP_PREFIX = 'faces:'         # `models remove people` deletes every such measurement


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
    vector = np.asarray(face.vector, '<f4').tobytes()
    return {'box': [round(float(v), 6) for v in face.box],
            'landmarks': [round(float(v), 6) for v in face.landmarks],
            'pixels': int(face.pixels), 'confidence': round(float(face.confidence), 4),
            'vector': base64.b64encode(vector).decode()}


def from_saved(values):
    """The Faces in what was measured for a photo."""
    return [Face(tuple(v['box']), tuple(v['landmarks']), v['pixels'], v['confidence'],
                 np.frombuffer(base64.b64decode(v['vector']), '<f4')) for v in values]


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


class _YuNetSFace:
    def __init__(self, contents):
        # From memory: OpenCV can't open paths with accents on Windows, and this way
        # it only gets the content that was checked. FaceRecognizerSF can't do that.
        detector, recogniser = (np.frombuffer(contents[f.name], np.uint8)
                                for f in _YUNET_SFACE_FILES)
        self._detector = cv2.FaceDetectorYN.create(
            'onnx', detector, np.empty(0, np.uint8), (320, 320), _CONFIDENCE, _OVERLAP)
        self._recogniser = cv2.dnn.readNetFromONNX(recogniser)
        # Both keep the size of the photo or the current face between calls.
        self._lock = threading.Lock()

    def __call__(self, bgr):
        with self._lock:
            return self._faces(bgr)

    def _faces(self, bgr):
        height, width = bgr.shape[:2]
        faces = []
        for row in merged(self._detected(bgr)):
            box = visible_box(row, width, height)
            if box is None:
                continue
            faces.append(Face(
                box=(box[0] / width, box[1] / height, box[2] / width, box[3] / height),
                landmarks=tuple((row[4:14].reshape(5, 2) / (width, height)).ravel()),
                pixels=int(min(box[2:])), confidence=row[14],
                vector=self._vector(bgr, row[4:14].reshape(5, 2))))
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

    def _vector(self, bgr, landmarks):
        face = cv2.warpAffine(bgr, _alignment(landmarks), (_INPUT, _INPUT))
        self._recogniser.setInput(cv2.dnn.blobFromImage(face, swapRB=True))
        vector = self._recogniser.forward().ravel().astype(np.float32)
        return vector / max(float(np.linalg.norm(vector)), 1e-12)


# OpenCV's collection of models, always as it was at this commit.
_ZOO = ('https://media.githubusercontent.com/media/opencv/opencv_zoo/'
        'eb9f4f2d4b79b58e5513b5d25d5f0243a8357bf4/models/')

_YUNET_SFACE_FILES = (
    ModelFile(name='face_detection_yunet_2026may.onnx', title='YuNet, which finds faces',
              url=_ZOO + 'face_detection_yunet/face_detection_yunet_2026may.onnx', size=229738,
              sha256='ebafce4e3c118d6554634be5c27ab333b4c047a9a8c3faf1d7cf93101c22f0f0',
              licence='MIT'),
    ModelFile(name='face_recognition_sface_2021dec.onnx', title='SFace, which tells them apart',
              url=_ZOO + 'face_recognition_sface/face_recognition_sface_2021dec.onnx',
              size=38696353,
              sha256='0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79',
              licence='Apache 2.0'),
)

YUNET_SFACE = Entry(
    id='yunet-2026may+sface-2021dec', version=1, files=_YUNET_SFACE_FILES, load=_YuNetSFace,
    # OpenCV gives 0.363. Stricter, because two merged people are worse than one
    # person split in two.
    alike=0.40, alike_range=(0.30, 0.60), smallest=40)

CURRENT = YUNET_SFACE
