"""When photos were taken: reading it, sessions, and ranges of dates.

A time is what the camera recorded, as text such as 2024-06-01T19:02:33, without a time
zone. It is never converted into seconds, because that depends on the time zone of the
computer. The text also sorts correctly.

A range has a `start` and an `end` to the minute, such as 2024-06-01T19:02, and both minutes
belong to it. None is an open end.
"""

import io
import logging
import re
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta

from PIL import Image

from . import images, workers

logger = logging.getLogger(__name__)

# A new session starts after a longer time than this without a photo.
SESSION_GAP = timedelta(hours=2)

_MINUTE = len('2024-06-01T19:02')

# {path: (size and time of change of the file, when the photo was taken or None)}, for as long
# as the program runs.
_known = {}
_lock = threading.Lock()


# --------------------------------------------------------------------------- #
#  One photo
# --------------------------------------------------------------------------- #
def exif_date(img):
    """The capture date of an open image as written in its EXIF data, or None.

    The date is the REAL one (DateTimeOriginal). Deliberately not the file's date or the
    EXIF DateTime: those say when the file was copied or last edited."""
    try:
        # 0x8769 = the Exif sub-IFD, 0x9003 = DateTimeOriginal
        value = img.getexif().get_ifd(0x8769).get(0x9003)
        return str(value) if value else None
    except Exception:                # each image library raises its own kinds
        return None


def _time_of(date):
    """An EXIF date as a time, or None if it isn't one, such as 0000:00:00 00:00:00."""
    numbers = re.fullmatch(r'([0-9]{4}):([0-9]{2}):([0-9]{2}) ([0-9]{2}):([0-9]{2}):([0-9]{2})',
                           (date or '').strip(' \0'))
    try:
        return datetime(*map(int, numbers.groups())).isoformat() if numbers else None
    except ValueError:
        return None


def _read(path):
    if images.is_raw(path):
        return _read_raw(path)
    # Not images.open_image_pil(), which reads TIFF files completely.
    with Image.open(path) as img:
        return _time_of(exif_date(img))


def _read_raw(path):
    """From the embedded preview, or else what LibRaw found. Never develops the photo."""
    if not images.HAS_RAWPY:
        return None
    with open(path, 'rb') as file:   # LibRaw's own errors don't say that this is not possible
        file.read(1)
    with images.rawpy.imread(str(path)) as raw:
        try:
            with Image.open(io.BytesIO(raw.extract_thumb().data)) as preview:
                taken = _time_of(exif_date(preview))
        except Exception as e:       # no preview, or not a JPEG
            logger.debug(f'no date in the preview of {path}: {e}')
            taken = None
        other = None if taken else getattr(raw, 'other', None)      # not in older versions
    # Without a date, LibRaw reports the start of 1970, in the time zone of the computer.
    return other.timestamp.isoformat()[:19] if other and other.timestamp.year > 1970 else taken


def _taken(photo):
    """(when the photo was taken or None, the error if the file is out of reach or None).
    Remembers the time, unless the file is out of reach or was changed: that can be different
    the next time. A damaged photo is only one without a date."""
    key, version = str(photo.path), (photo.size, photo.mtime)
    known = _known.get(key)
    if known and known[0] == version:
        return known[1], None
    taken, error, remember = None, None, True
    try:
        taken = _read(photo.path)
    except Exception as e:           # one odd photo must not keep the others from being read
        logger.debug(f'no date in {photo.path}: {e}', exc_info=True)
        # Without an errno, it is damaged. LibRaw doesn't say whether it is that or the card.
        error = e if getattr(e, 'errno', None) is not None else None
        remember = error is None and type(e).__name__ != 'LibRawIOError'
    try:
        remember = remember and photo.is_unchanged()
    except OSError as e:             # gone, for example with its memory card
        error, remember = None if taken else error or e, False
    if remember:
        with _lock:
            _known[key] = version, taken
    return taken, error


# --------------------------------------------------------------------------- #
#  Many photos
# --------------------------------------------------------------------------- #
def read(photos, watch, at_once=None, problems=None):
    """{name: when it was taken, or None} for these Photos. Reads only the files that it
    doesn't know yet. `watch(done, total, photo)` can raise Stopped. `problems` gets
    {name: the OSError} of the files that are out of reach: they may well have a date."""
    photos, taken = {p.name: p for p in photos}, {}

    def use(name, found):
        taken[name], error = found
        if error and problems is not None:
            problems[name] = error

    workers.for_each(photos, lambda name: _taken(photos[name]), use,
                     lambda done, total, name: watch(done, total, photos[name]),
                     at_once or workers.photos_at_once())
    return taken


@dataclass
class Session:
    """Photos without a long gap between them."""
    first: str
    last: str
    count: int


def sessions(times):
    """The Sessions in these times, in their order."""
    found, before = [], None
    for time in sorted(times):
        now = datetime.fromisoformat(time)
        if before is None or now - before > SESSION_GAP:
            found.append(Session(time, time, 0))
        found[-1].last, before = time, now
        found[-1].count += 1
    return found


# --------------------------------------------------------------------------- #
#  Ranges
# --------------------------------------------------------------------------- #
def limit(text, end=False):
    """The start or the end of a range, from a date or a date with a time. A date alone is
    the whole day. Raises ValueError if it is neither."""
    parts = re.fullmatch(r'([0-9]{4}-[0-9]{2}-[0-9]{2})(?:[T ]([0-9]{2}:[0-9]{2}))?', text)
    if not parts:
        raise ValueError(text)
    time = f"{parts[1]}T{parts[2] or ('23:59' if end else '00:00')}"
    datetime.strptime(time, '%Y-%m-%dT%H:%M')     # raises ValueError if there is no such time
    return time


def is_in(taken, start, end):
    """Whether a photo belongs to a range. One without a date only belongs to the full one."""
    if start is None and end is None:
        return True
    minute = taken and taken[:_MINUTE]
    return bool(minute) and (start is None or start <= minute) and (end is None or minute <= end)
