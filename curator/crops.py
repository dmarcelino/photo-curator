"""Suggesting closer crops for photos in which the people are far away.

Decides from values only: it opens no file, and doesn't know which models found the
faces and bodies. It only avoids clear mistakes, so nothing is cropped before the user
has seen it. When in doubt, there is no suggestion.

Places are fractions of the upright photo. A box is left, top, width and height.
"""

from dataclasses import dataclass
from typing import Tuple

import numpy as np

# Which photos get a suggestion.
_DISTANT = 0.08                # the largest face is less high than this part of the photo
_NARROW = 0.5                  # the main people take up less than this part of its width
_MAIN = 0.5                    # they are at least this part as tall as the largest face

# How much closer, the closest first. Without any vertical ones, none is suggested.
ZOOMS = (1.4, 1.35, 1.3, 1.25, 1.2)
VERTICAL_ZOOMS = (1.2, 1.1, 1.0)
_SMALLEST = 2048               # pixels, of the longest side of a crop

# The space around people: parts of the crop around bodies, and of the face around faces.
_BESIDE, _ABOVE, _BELOW = 0.04, 0.05, 0.03
_AROUND_FACE = 0.3
_AT_EDGE = 0.015               # this close to the edge of the photo, someone is cut off by it

# Where the faces should be, as parts of the crop.
_SIDEWAYS, _FROM_TOP = (1 / 3, 2 / 3), (0.25, 0.42)
_LOOKS_ASIDE, _SPACE_TO_LOOK = 0.25, 0.12

# Who is next to a main person, as parts of that person: how tall, how much of the height
# they have in common, and how wide the gap can be.
_AS_TALL, _IN_COMMON, _GAP = 0.6, 0.5, 0.5

_POSITIONS = 101               # how many are tried in each direction
_ROUNDING = 1e-9


@dataclass(frozen=True)
class Crop:
    """A part of a photo that is suggested to the user."""
    kind: str                  # 'same' shape as the photo, or 'vertical'
    zoom: float                # how many times closer
    box: Tuple[float, ...]


def pixels(box, width, height):
    """(left, top, right, bottom) of a box in a photo of this size, at least one pixel."""
    left, top = min(round(box[0] * width), width - 1), min(round(box[1] * height), height - 1)
    return (left, top, max(left + 1, min(round((box[0] + box[2]) * width), width)),
            max(top + 1, min(round((box[1] + box[3]) * height), height)))


# --------------------------------------------------------------------------- #
#  Which photos
# --------------------------------------------------------------------------- #
def main_faces(faces, smallest):
    """The faces of the people that the photo is about, however far away they are. Faces
    under `smallest` pixels don't count. brighter.py uses it too."""
    faces = [f for f in faces if f.pixels >= smallest]
    largest = max((f.box[3] for f in faces), default=0)
    return [f for f in faces if f.box[3] >= _MAIN * largest]


def main_people(faces, smallest):
    """The main faces if they are far away, or else an empty list."""
    main = main_faces(faces, smallest)
    if not main or max(f.box[3] for f in main) >= _DISTANT:
        return []
    width = max(f.box[0] + f.box[2] for f in main) - min(f.box[0] for f in main)
    return main if width < _NARROW else []


# --------------------------------------------------------------------------- #
#  Suggesting
# --------------------------------------------------------------------------- #
def suggestions(faces, bodies, size, smallest):
    """The Crops for a photo of this size (width and height in pixels), at most one of each
    kind. `bodies` are the boxes of everyone who was found, with or without a face."""
    main = main_people(faces, smallest)
    of_main = _bodies_of(main, bodies)
    if not of_main:
        return []
    photo = _Photo(size, [f.box for f in faces if f.pixels >= smallest], bodies)
    middle = [np.mean([f.box[i] + f.box[i + 2] / 2 for f in main]) for i in (0, 1)]
    height = np.clip(middle[1], *_FROM_TOP)
    aside = _direction(main)
    beside = (np.clip(middle[0], *_SIDEWAYS) if abs(aside) < _LOOKS_ASIDE
              else 0.5 - _SPACE_TO_LOOK * np.sign(aside))
    found = [photo.crop('same', ZOOMS, of_main, (), middle, (beside, height))]

    if size[0] > size[1]:
        near = _next_to(of_main, bodies)
        # With them if they fit, or else without any part of them.
        for those, out in ((of_main + near, ()), (of_main, near)) if near else ((of_main, ()),):
            left = min(bodies[i][0] for i in those)
            right = max(bodies[i][0] + bodies[i][2] for i in those)
            vertical = photo.crop('vertical', VERTICAL_ZOOMS, those, out,
                                  ((left + right) / 2, middle[1]), (0.5, height))
            if vertical:
                found.append(vertical)
                break
    return [crop for crop in found if crop]


def _bodies_of(faces, bodies):
    """The positions in `bodies` of those that the faces belong to, or None if one is
    missing. Each face needs a body of its own: one box can hide a second person."""
    def fits(face, body):
        x, y = face.box[0] + face.box[2] / 2, face.box[1] + face.box[3] / 2
        return (body[0] <= x <= body[0] + body[2] and body[3] >= 1.5 * face.box[3]
                and body[1] - face.box[3] <= y <= body[1] + 0.4 * body[3] + face.box[3] / 2)

    # The smallest that fits, unless another face has no other one.
    suitable = [sorted((i for i, body in enumerate(bodies) if fits(face, body)),
                       key=lambda i: bodies[i][2] * bodies[i][3]) for face in faces]
    owner = {}

    def assign(face, tried):
        for i in suitable[face]:
            if i not in tried:
                tried.add(i)
                if i not in owner or assign(owner[i], tried):
                    owner[i] = face
                    return True
        return False
    return sorted(owner) if all([assign(face, set()) for face in range(len(faces))]) else None


def _direction(faces):
    """Where people look, from -1 (left) to 1 (right): the nose is not in the middle
    between the eyes then."""
    turned = []
    for face in faces:
        (eye, _), (other, _), (nose, _) = np.reshape(face.landmarks, (5, 2))[:3]
        turned.append(np.clip((nose - (eye + other) / 2) / max(abs(other - eye), 1e-6), -1, 1))
    return float(np.mean(turned))


def _next_to(main, bodies):
    """The positions in `bodies` of those right next to one of `main`. Not of those next to
    them in turn, or a crowd would be one group."""
    def is_next_to(other, person):
        in_common = (min(other[1] + other[3], person[1] + person[3])
                     - max(other[1], person[1]))
        gap = max(other[0] - person[0] - person[2], person[0] - other[0] - other[2])
        return (other[3] >= _AS_TALL * person[3] and in_common >= _IN_COMMON * person[3]
                and gap <= _GAP * person[2])
    return [i for i, body in enumerate(bodies)
            if i not in main and any(is_next_to(body, bodies[m]) for m in main)]


class _Photo:
    """Where people are in a photo, and the crops that cut nobody off."""

    def __init__(self, size, faces, bodies):
        self._size, self._faces, self._bodies = size, faces, bodies

    def crop(self, kind, zooms, inside, outside, point, wanted):
        """The closest Crop with the bodies `inside` it and none of those `outside`, or None.
        Of its possible positions, the one that has the `point` of the photo closest to the
        `wanted` place in the crop."""
        width, height = self._size
        for zoom in zooms:
            w, h = 1 / zoom, 1 / zoom
            if kind == 'vertical':
                w *= (height / width) ** 2
            if round(max(w * width, h * height)) < _SMALLEST:
                continue
            x, y = np.linspace(0, 1 - w, _POSITIONS), np.linspace(0, 1 - h, _POSITIONS)
            distance = np.where(
                self._possible(x, y, w, h, inside, outside),
                (((point[0] - x) / w - wanted[0]) ** 2)[:, None]
                + ((point[1] - y) / h - wanted[1]) ** 2, np.inf)
            i, j = np.unravel_index(distance.argmin(), distance.shape)
            if distance[i, j] < np.inf:
                return Crop(kind, zoom, (float(x[i]), float(y[j]), w, h))
        return None

    def _possible(self, x, y, w, h, inside, outside):
        """Whether a crop of this size cuts nobody off, for each left and top edge."""
        possible = np.ones((len(x), len(y)), bool)
        for i, (left, top, width, height) in enumerate(self._bodies):
            if i in inside:
                possible &= (_has_space(x, w, left, width, _BESIDE * w, _BESIDE * w)[:, None]
                             & _has_space(y, h, top, height, _ABOVE * h, _BELOW * h))
                continue
            possible_here = (_is_outside(x, w, left, width)[:, None]
                             | _is_outside(y, h, top, height))
            if i not in outside:
                possible_here |= (_is_inside(x, w, left, width)[:, None]
                                  & _is_inside(y, h, top, height))
            possible &= possible_here
        for left, top, width, height in self._faces:
            around = _AROUND_FACE * width, _AROUND_FACE * height
            possible &= (_has_space(x, w, left, width, around[0], around[0])[:, None]
                         & _has_space(y, h, top, height, around[1], around[1]))
        return possible


# Each of these is about one direction: for crops of this `size` that begin at `starts`, and
# somebody who begins at `start` and is `length` long.
def _has_space(starts, size, start, length, before, after):
    """Whether they are in the crop with space on both sides. At an edge of the photo that
    the crop keeps, there is as much as in the photo. Who ends there needs that edge."""
    end, ends = start + length, starts + size
    return (((starts <= _ROUNDING) | ((start > _AT_EDGE) & (start - starts >= before)))
            & ((ends >= 1 - _ROUNDING) | ((end < 1 - _AT_EDGE) & (ends - end >= after))))


def _is_inside(starts, size, start, length):
    return (starts <= start + _ROUNDING) & (starts + size >= start + length - _ROUNDING)


def _is_outside(starts, size, start, length):
    return (starts >= start + length - _ROUNDING) | (starts + size <= start + _ROUNDING)
