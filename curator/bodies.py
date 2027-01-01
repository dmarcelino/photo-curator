"""Whole bodies in a photo, and the model that finds them.

They are only used for suggesting crops, so that nobody is cut off. As in faces.py, to
use another model, add an entry and make it CURRENT.
"""

import threading
from dataclasses import dataclass
from typing import Callable, Tuple

import cv2
import numpy as np

from . import images
from .models import OPENCV_ZOO, ModelFile

STEP_PREFIX = 'bodies:'        # `models remove crops` deletes every such measurement


@dataclass(frozen=True)
class Entry:
    """A model that finds people, whichever way they look.

    `load` gets {file name: content} and returns the loaded model: a function that takes
    the upright pixels of a photo (BGR) and returns a box for each person: left, top,
    width and height, as fractions of the photo. Several threads can call it at once."""
    id: str
    version: int                         # raise it if the same photo would give other boxes
    files: Tuple[ModelFile, ...]
    load: Callable
    name: str = 'the model that finds bodies'

    @property
    def step(self):
        """The name of the measurement, so that models never share their data."""
        return STEP_PREFIX + self.id


def measuring(model):
    """The function that measure() needs: the size of the upright photo in pixels, and
    where people are in it."""
    def find(path):
        bgr = images.imread_bgr(str(path), reduced=False)
        if bgr is None:
            return None, False
        height, width = bgr.shape[:2]
        # The boxes would be somewhere else in the photo that the user sees. Without any,
        # there is no suggestion.
        boxes = model(bgr) if images.is_read_upright(path) else []
        return {'size': [width, height],
                'boxes': [[round(float(v), 6) for v in box] for box in boxes]}, True
    return find


# --------------------------------------------------------------------------- #
#  NanoDet
# --------------------------------------------------------------------------- #
_INPUT = 416                             # pixels, square
_STRIDES = (8, 16, 32)                   # the output has a grid of cells for each
# The scores and the distances for each stride, as the model file names them: the order in which
# OpenCV lists them depends on its version.
_OUTPUTS = ('792', '795', '814', '817', '836', '839')
_STEPS = np.arange(8)                    # distances to a side of the box, in strides
_PERSON = 0                              # the first of the 80 kinds of things it knows
_CONFIDENCE, _OVERLAP = 0.35, 0.6        # as in OpenCV's example for NanoDet
# In the order red, green, blue, as in that example.
_MEAN = np.array([103.53, 116.28, 123.675], np.float32)
_DEVIATION = np.array([57.375, 57.12, 58.395], np.float32)


def network_input(bgr):
    """(the photo in the middle of a black square, where it is in there: left, top, width
    and height in pixels)"""
    height, width = bgr.shape[:2]
    scale = _INPUT / max(width, height)
    w, h = max(1, round(width * scale)), max(1, round(height * scale))
    left, top = (_INPUT - w) // 2, (_INPUT - h) // 2
    square = np.zeros((_INPUT, _INPUT, 3), np.uint8)
    square[top:top + h, left:left + w] = cv2.resize(bgr, (w, h), interpolation=cv2.INTER_AREA)
    normal = (square[:, :, ::-1].astype(np.float32) - _MEAN) / _DEVIATION
    return cv2.dnn.blobFromImage(normal), (left, top, w, h)


def people_in(outputs, place):
    """The boxes of the people in what the network returned, as fractions of the photo
    that is at `place` in its input. For each stride, there are the scores of every cell
    for each kind of thing, and how likely each distance to the four sides is."""
    boxes, scores = [], []
    for stride, kinds, sides in zip(_STRIDES, outputs[::2], outputs[1::2]):
        cells = _INPUT // stride
        kinds = kinds.reshape(cells * cells, -1)
        # Only cells that take what they see for a person rather than for something else.
        found = np.flatnonzero((kinds.argmax(axis=1) == _PERSON)
                               & (kinds[:, _PERSON] >= _CONFIDENCE))
        likely = np.exp(sides.reshape(cells * cells, 4, len(_STEPS))[found])
        left, top, right, bottom = ((likely @ _STEPS) / likely.sum(axis=2) * stride).T
        x, y = (found % cells * stride + (stride - 1) / 2,
                found // cells * stride + (stride - 1) / 2)
        boxes.append(np.column_stack([x - left, y - top, left + right, top + bottom]))
        scores.append(kinds[found, _PERSON])
    boxes, scores = np.concatenate(boxes), np.concatenate(scores)
    if not len(boxes):
        return []
    kept = cv2.dnn.NMSBoxes(boxes.tolist(), scores.tolist(), _CONFIDENCE, _OVERLAP)
    return [box for box in (_visible(boxes[i], place) for i in np.ravel(kept)) if box]


def _visible(box, place):
    """The part of a box that is in the photo, as fractions of it, or None."""
    left, top, width, height = place
    x1, x2 = (min(max(0.0, (x - left) / width), 1.0) for x in (box[0], box[0] + box[2]))
    y1, y2 = (min(max(0.0, (y - top) / height), 1.0) for y in (box[1], box[1] + box[3]))
    return (x1, y1, x2 - x1, y2 - y1) if x2 > x1 and y2 > y1 else None


class _NanoDet:
    def __init__(self, contents):
        # From memory, for the same reasons as the models in faces.py.
        self._net = cv2.dnn.readNetFromONNX(np.frombuffer(contents[_NANODET.name], np.uint8))
        self._lock = threading.Lock()    # it keeps the current photo between calls

    def __call__(self, bgr):
        blob, place = network_input(bgr)
        with self._lock:
            self._net.setInput(blob)
            outputs = self._net.forward(_OUTPUTS)
        return people_in(outputs, place)


_NANODET = ModelFile(
    name='object_detection_nanodet_2022nov.onnx', title='NanoDet, which finds whole bodies',
    url=OPENCV_ZOO + 'object_detection_nanodet/object_detection_nanodet_2022nov.onnx',
    size=3800954, sha256='4b82da9944b88577175ee23a459dce2e26e6e4be573def65b1055dc2d9720186',
    licence='Apache 2.0', included=True)

NANODET = Entry(id='nanodet-2022nov', version=2, files=(_NANODET,), load=_NanoDet)

CURRENT = NANODET
