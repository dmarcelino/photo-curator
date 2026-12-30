"""Suggesting a brighter version of photos in which the faces are too dark to see well.

Which photos get one is decided from values only, without opening a file. The correction
brightens the dark parts of the whole photo, and not only the faces. It isn't used before
the user has seen it.

Lightness is L* of CIELAB, from 0 to 100, and brightness is the base-2 logarithm of the
luminance, so 1 more is one stop. All of it is for photos in sRGB.
"""

import math
from dataclasses import astuple, dataclass, replace

import cv2
import numpy as np
from PIL import Image

from .crops import main_faces

# Which photos get a suggestion.
_DARK = 30                     # the main faces are darker than this,
_DARKER = 20                   # and at least this much darker than the rest of the photo

# How much brighter.
_USUAL = 10                    # so much darker than the rest is nothing to correct,
_PART = 0.6                    # and this part of what is more than that is corrected
_MOST = 1.0                    # stops
_LITTLE = 0.5                  # so much of that for "A little brighter"

_LIGHT = 85                    # from this lightness on, nothing changes
_ABOVE_FACES = 0.3             # stops above the faces, up to which everything changes fully


@dataclass(frozen=True)
class Brighter:
    """What makes the brighter version of a photo. The user accepts and undoes it as a whole."""
    stops: float               # how much brighter the dark parts get
    dark: float                # up to this brightness, everything counts as dark
    light: float               # from this brightness on, nothing changes


# --------------------------------------------------------------------------- #
#  Suggesting
# --------------------------------------------------------------------------- #
def suggestion(faces, lightness, smallest):
    """The Brighter for a photo, or None. `lightness` is what faces.measuring_lightness()
    measured for these faces. Those under `smallest` pixels don't count."""
    those, rest = main_faces(faces, smallest), lightness['rest']
    main = [value for face, value in zip(faces, lightness['faces'])
            if any(face is one for one in those)]
    if not main or rest is None:
        return None
    face = float(np.median(main))
    darker = round(rest - face, 6)                # not 19.999999999999996
    if face >= _DARK or darker < _DARKER:
        return None
    now = _brightness(face)
    stops = min(_MOST, _brightness(face + _PART * (darker - _USUAL)) - now)
    return Brighter(stops, now + _ABOVE_FACES, _brightness(_LIGHT))


def a_little(how):
    """The Brighter with half of the effect, for those who find the suggested one too much."""
    return replace(how, stops=_LITTLE * how.stops)


def _brightness(lightness):
    luminance = ((lightness + 16) / 116) ** 3 if lightness > 8 else lightness / 903.3
    return math.log2(max(luminance, _BLACK))


# --------------------------------------------------------------------------- #
#  The correction
# --------------------------------------------------------------------------- #
# Never change anything below for versions that are accepted already: they are saved as the
# three numbers of a Brighter, and have to look the same later. For another correction, add
# one, and save which of them belongs to an accepted version.
_BLACK = 1e-4                  # luminance; everything darker counts as this
_SMALL = 1024                  # pixels, the longest side of the copy for the filter
_RADIUS = 1 / 60               # of the filter, as a part of the longest side
_EDGE = 0.1                    # its epsilon: a larger variance is an edge
_ROWS = 64                     # how many are corrected at a time

# From 8 bits to linear light and back. The table back is so fine that a value that isn't
# changed stays the same.
_levels = np.arange(256) / 255
_LINEAR = np.where(_levels <= 0.04045, _levels / 12.92,
                   ((_levels + 0.055) / 1.055) ** 2.4).astype(np.float32)
_FINE = 65535
_fine = np.arange(_FINE + 1) / _FINE
_SRGB = (np.where(_fine <= 0.0031308, _fine * 12.92,
                  1.055 * _fine ** (1 / 2.4) - 0.055) * 255 + 0.5).astype(np.uint8)
_LUMINANCE = np.array([[0.2126, 0.7152, 0.0722]], np.float32)


class Correction:
    """Brightens a photo, or a part of it, as a Brighter says.

    What counts as dark is not decided for each pixel, but for its surroundings up to the
    next edge (a guided filter). That keeps the contrast of details, without halos. It is
    found out on a small copy of the whole `photo`, so that the result is the same in every
    size, and a part looks like the same part of the whole. `photo` is an RGB image."""

    def __init__(self, how, photo):
        self._stops, self._dark, self._light = astuple(how)
        scale = min(1, _SMALL / max(photo.size))
        small = photo if scale == 1 else photo.resize(
            [max(1, round(side * scale)) for side in photo.size], Image.Resampling.BOX)
        self._size = photo.size
        # How the surroundings follow from a pixel, for each place: factor * pixel + offset.
        self._factor, self._offset = _guided_filter(_brightness_of(_LINEAR[np.asarray(small)]))

    def apply(self, img, left=0, top=0):
        """Brighten `img` in place: the photo, or the part of it that begins at `left` and
        `top`. In strips, so that a large photo isn't in memory several times."""
        for row in range(0, img.height, _ROWS):
            area = 0, row, img.width, min(row + _ROWS, img.height)
            linear = _LINEAR[np.asarray(img.crop(area))]
            rows = np.arange(top + row, top + area[3])
            factor, offset = (self._enlarged(x, rows)[:, left:left + img.width]
                              for x in (self._factor, self._offset))
            around = factor * _brightness_of(linear) + offset
            t = np.clip((around - self._dark) / (self._light - self._dark), 0, 1)
            times = np.exp2(self._stops * (1 - t * t * (3 - 2 * t)))
            brighter = np.minimum(linear * times[..., None], 1)
            img.paste(Image.fromarray(_SRGB[(brighter * _FINE + 0.5).astype(np.uint16)]), area)

    def _enlarged(self, values, rows):
        """These rows of `values`, as they are in the size of the photo."""
        width, height = self._size
        y = np.clip((rows + 0.5) * len(values) / height - 0.5, 0, len(values) - 1)
        above = y.astype(int)
        below = np.minimum(above + 1, len(values) - 1)
        part = (y - above)[:, None].astype(np.float32)
        between = values[above] * (1 - part) + values[below] * part
        return cv2.resize(between, (width, len(rows)), interpolation=cv2.INTER_LINEAR)


def _brightness_of(linear):
    # Not with a matrix product: NumPy starts threads for it, which was extremely slow with
    # several photos at the same time.
    return np.log2(np.maximum(_one_channel(cv2.transform(linear, _LUMINANCE)), _BLACK))


def _one_channel(values):
    return values.reshape(values.shape[:2])


def _guided_filter(values):
    radius = max(1, round(max(values.shape) * _RADIUS))

    def mean(x):
        return cv2.blur(x, (2 * radius + 1, 2 * radius + 1))
    around = mean(values)
    variance = mean(values * values) - around * around
    factor = variance / (variance + _EDGE)
    return mean(factor), mean(around - factor * around)
