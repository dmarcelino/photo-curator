"""Measuring photos, and reusing what was measured before.

Each step measures something else, and is saved on its own. A step has a version
number: raise it whenever the same photo would get other values than before,
also because of a new version of OpenCV, Pillow, rawpy or pillow-heif. Values
from another version are not used any more.
"""

import base64
import logging

import cv2
import numpy as np

from . import images
from .dedup import orb_features, signature_and_date
from .ranking import AdvancedPhotoAnalyzer
from .sharpness import quick_quality, region_sharpness, sharpness_score
from .store import identity

logger = logging.getLogger(__name__)

VERSIONS = {'cull': 2, 'dedup': 2, 'orb': 2, 'rank': 2}

CHANGED = 'it changed while it was measured'
UNREADABLE = 'the file is damaged or not a photo'
GONE = 'the file is no longer there'


class PhotoProblem(Exception):
    """A photo could not be measured. The message is the reason."""


# --------------------------------------------------------------------------- #
#  The steps: each returns (values, or None if unreadable; are they complete?)
# --------------------------------------------------------------------------- #
def _cull(path):
    bgr = images.imread_bgr(str(path))       # RAW-aware
    if bgr is None:
        return None, False
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    return {'sharpness': region_sharpness(gray), 'quality': quick_quality(bgr, gray)}, True


def _dedup(path):
    # Not the same as in Cull: decoded to grey values, instead of converted.
    gray = images.imread_gray(str(path))
    signature, date = signature_and_date(path)
    if gray is None and signature is None:
        return None, False
    return {'signature': None if signature is None else np.packbits(signature).tobytes().hex(),
            'sharpness': 0.0 if gray is None else sharpness_score(gray),
            'date': date}, not (gray is None or signature is None)


def _orb(path):
    found = orb_features(path)
    if found is None:
        return None, False
    count, descriptors = found
    data = b'' if descriptors is None else descriptors.tobytes()
    return {'count': count, 'descriptors': base64.b64encode(data).decode()}, True


def _rank(path):
    scores = AdvancedPhotoAnalyzer().analyze_image(path)
    return scores, scores is not None


_STEPS = {'cull': _cull, 'dedup': _dedup, 'orb': _orb, 'rank': _rank}


def signature_of(values):
    """The signature in what `dedup` measured, as add_photo() needs it."""
    if values['signature'] is None:
        return None
    return np.unpackbits(np.frombuffer(bytes.fromhex(values['signature']), np.uint8)).astype(bool)


def features_of(values):
    """The features in what `orb` measured, as orb_features() returned them."""
    data = np.frombuffer(base64.b64decode(values['descriptors']), np.uint8)
    return values['count'], data.reshape(-1, 32) if data.size else None


# --------------------------------------------------------------------------- #
#  Measuring with reuse
# --------------------------------------------------------------------------- #
def measure(store, photo, step, version=None, function=None, or_saved=None):
    """What `step` says about the photo: saved values, or else new ones, which
    are saved at once. Raises PhotoProblem if there are none; the next run then
    tries again.

    A step that isn't one of the above, because it needs a model, comes with its
    version and the function that measures. `or_saved` is the name and version of
    another step whose saved values are as good, and are used first."""
    version, function = version or VERSIONS[step], function or _STEPS[step]
    try:
        if not photo.is_unchanged():
            raise PhotoProblem(CHANGED)
        if photo.identity is None:
            found = identity(photo.path)
            if not photo.is_unchanged():
                raise PhotoProblem(CHANGED)
            photo.identity = found
        for saved in (or_saved, (step, version)):
            values = store.measurement(photo, *saved) if saved else None
            if values is not None:
                store.add(photo)
                return values
        try:
            values, complete = function(photo.path)
        except Exception as e:       # one odd photo must not end the run
            logger.warning(f'could not measure {photo.path}: {e}', exc_info=True)
            values, complete = None, False
        if not photo.is_unchanged():
            raise PhotoProblem(CHANGED)
    except FileNotFoundError:
        raise PhotoProblem(GONE) from None
    except OSError as e:
        raise PhotoProblem(e.strerror or str(e)) from e
    if values is None:
        raise PhotoProblem(UNREADABLE)
    if complete:
        store.save_measurement(photo, step, version, values)
    return values
