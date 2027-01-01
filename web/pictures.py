"""The pictures that the page shows, as files, with their addresses, and the details of a photo.
Each function works from its arguments, and knows nothing about what the app remembers while it
runs."""

import hashlib
import logging
import os
import threading
import time
import uuid
from pathlib import Path
from urllib.parse import quote

from PIL import Image, ImageOps

from curator import faces, images, paths
from curator.export import write_preview
from curator.images import open_image_pil

logger = logging.getLogger(__name__)


def _thumb_cache_path(image_path):
    p = Path(image_path)
    try:
        mtime = p.stat().st_mtime
    except OSError:
        mtime = 0
    # The trailing version tag invalidates old cached thumbnails when the
    # thumbnail logic changes (v2 = EXIF orientation applied).
    key = hashlib.md5(f"{image_path}:{mtime}:v2".encode()).hexdigest()
    return paths.cache_folder() / f"{key}.jpg"


def _write_whole(out, write):
    """Let `write` make a file, and only then give it its name, so that no other request gets
    half of it. The system can have removed the cache folder since the page started."""
    if not out.parent.is_dir() and not paths.restore_cache_folder():
        raise FileNotFoundError(f'The folder {out.parent} is gone')
    part = out.with_name(f'{out.stem}_{uuid.uuid4().hex}.part')
    try:
        write(part)
        os.replace(part, out)
    finally:
        part.unlink(missing_ok=True)


# The thumbnails that couldn't be made because the photo couldn't be read, with the time. The page
# asks again for a small picture that didn't arrive, and can't tell why it didn't. Reading a damaged
# photo again at once gives nothing new, and a RAW file takes long. A changed photo has another file
# here, so it is read at once.
AGAIN_AFTER = 60                             # seconds
_unreadable, _unreadable_lock = {}, threading.Lock()


def _was_unreadable(out):
    with _unreadable_lock:
        when = _unreadable.get(out)
        return when is not None and time.monotonic() - when < AGAIN_AFTER


def _remember_unreadable(out):
    now = time.monotonic()
    with _unreadable_lock:
        for old in [o for o, when in _unreadable.items() if now - when >= AGAIN_AFTER]:
            del _unreadable[old]
        _unreadable[out] = now


def make_thumb_file(image_path, size=300):
    out = _thumb_cache_path(image_path)
    if out.exists():
        return out
    if _was_unreadable(out):
        return None
    try:
        img = open_image_pil(image_path)   # RAW-aware (uses embedded preview)
        img.draft('RGB', (size * 2, size * 2))
        # Honor the EXIF orientation flag so portrait photos aren't shown
        # sideways in thumbnails (the full-size view already auto-rotates).
        img = ImageOps.exif_transpose(img)
        img = img.convert('RGB')
        img.thumbnail((size, size), Image.Resampling.BILINEAR)
    except Exception as e:
        logger.warning(f"thumb fail {image_path}: {e}")
        _remember_unreadable(out)
        return None
    try:                                     # not remembered: the next time, there can be room
        _write_whole(out, lambda part: img.save(part, format='JPEG', quality=80))
        return out
    except Exception as e:
        logger.warning(f"thumb fail {image_path}: {e}")
        return None


def thumb_url(image_path):
    # The &v tag busts the BROWSER's HTTP cache when thumbnail logic changes
    # (v2 = EXIF orientation applied). Without it, the browser keeps serving the
    # previously-cached (sideways) thumbnail for the same URL.
    return '/api/thumb?path=' + quote(str(image_path)) + '&v=2'


def _face_url(photo, number):
    # The time makes it another address once the photo was edited.
    return f'/api/face?path={quote(str(photo.path))}&number={number}&v={photo.mtime}'


def _around(box, width, height):
    """(left, top, side) of a square around a face in a photo of this size."""
    left, top, w, h = box[0] * width, box[1] * height, box[2] * width, box[3] * height
    side = max(1, min(round(1.5 * max(w, h)), width, height))
    return (min(max(0, round(left + w / 2 - side / 2)), width - side),
            min(max(0, round(top + h / 2 - side / 2)), height - side), side)


def _face_file(photo, those, number, size):
    """A thumbnail of one of `those` faces in the photo, or None. Makes those of all of them."""
    path = str(photo.path)
    key = hashlib.md5(f'{path}:{photo.mtime}:{faces.CURRENT.step}:'
                      f'{faces.CURRENT.version}'.encode()).hexdigest()
    out = paths.face_folder() / f'{key}_{number}.jpg'
    if out.exists():
        return out
    try:
        if not photo.is_unchanged():           # the faces are somewhere else by now
            return None
        # Decoded like for the model, so that the boxes fit whatever the format.
        bgr = images.imread_bgr(path, reduced=False)
        if bgr is None:
            return None
        # Not with its parents: only restore_cache_folder() makes a cache folder that is gone,
        # so that it is private, and not one that was removed because the app ends.
        if not paths.cache_folder().is_dir():
            paths.restore_cache_folder()
        paths.face_folder().mkdir(mode=0o700, exist_ok=True)
        for n, face in enumerate(those):
            left, top, side = _around(face.box, bgr.shape[1], bgr.shape[0])
            square = Image.fromarray(bgr[top:top + side, left:left + side, ::-1])
            square.thumbnail((size, size), Image.Resampling.LANCZOS)
            square.save(paths.face_folder() / f'{key}_{n}.jpg', format='JPEG', quality=85)
        return out
    except OSError as e:
        logger.warning(f"face thumb fail {path}: {e}")
        return None


def _version(photo, box, how):
    # Another address for another picture, because browsers keep it.
    return hashlib.md5(f'{photo.mtime}:{box}:{how}'.encode()).hexdigest()[:12]


def _crop_url(photo, kind, box, how):
    """A part of a photo, with the Brighter that the user accepted, or None: the page never shows a
    part in a way in which it won't be exported."""
    return (f'/api/crop?path={quote(str(photo.path))}&kind={kind}'
            f"&v={_version(photo, box, how)}")


def _brighter_url(photo, kind, box, how):
    """The photo with this Brighter, or as it is, and only the accepted part, `box`."""
    return (f'/api/brighter?path={quote(str(photo.path))}&kind={kind}'
            f'&v={_version(photo, box, how)}')


def crop_file(photo, box, how=None, size=1600):
    """A small JPEG of a part of a photo, brighter if there is a Brighter, or None."""
    key = hashlib.md5(f'{photo.path}:{photo.mtime}:{box}:{size}:crop-v2'
                      f'{how or ""}'.encode()).hexdigest()
    out = paths.cache_folder() / f'{key}_crop.jpg'
    try:
        if not photo.is_unchanged():
            return None
        if not out.exists():
            _write_whole(out, lambda part: write_preview(photo.path, part, box, size, how))
        return out
    except Exception as e:           # each image library raises its own kinds
        logger.warning(f"crop preview fail {photo.path}: {e}")
        return None


# The longest side of the large view, in pixels. An original can have 20 MB or more, which takes
# too long when the page is open on another computer, or the photos are on a slow card.
VIEW_SIZE = 2560


def _view_file(image_path):
    """A JPEG of a photo for the large view, in any format that the app reads, or None.
    Cached on disk like thumbnails, keyed by path+mtime."""
    try:
        mtime = os.path.getmtime(image_path)
        key = hashlib.md5(f"{image_path}:{mtime}:view-v1:{VIEW_SIZE}".encode()).hexdigest()
        out = paths.cache_folder() / f"{key}_view.jpg"
        if not out.exists():
            _write_whole(out, lambda part: write_preview(image_path, part, None, VIEW_SIZE))
        return out
    except Exception as e:           # each image library raises its own kinds
        logger.warning(f"view fail {image_path}: {e}")
        return None


def _ratio(v):
    try:
        return float(v)
    except Exception:
        try:
            return v.numerator / v.denominator
        except Exception:
            return None


def _gps_to_deg(val, ref):
    try:
        d = _ratio(val[0]); m = _ratio(val[1]); s = _ratio(val[2])
        deg = d + m / 60.0 + s / 3600.0
        if ref in ('S', 'W'):
            deg = -deg
        return round(deg, 6)
    except Exception:
        return None


def extract_exif(path):
    """Pull human-friendly capture details from a photo's EXIF."""
    from PIL.ExifTags import TAGS, GPSTAGS
    out = {}
    try:
        # RAW-aware: for RAW files this reads the embedded JPEG preview,
        # which carries the camera's full EXIF block.
        with open_image_pil(path) as img:
            exif = img.getexif()
            if not exif:
                return out
            tags = {TAGS.get(k, k): v for k, v in exif.items()}
            # Capture time, lens and shooting settings live in the Exif sub-IFD
            try:
                sub = exif.get_ifd(0x8769)
                subtags = {TAGS.get(k, k): v for k, v in sub.items()}
            except Exception:
                subtags = {}
            # Date / time. DateTime is when the file was last changed, so it's
            # only the fallback.
            dt = subtags.get('DateTimeOriginal') or tags.get('DateTime')
            if isinstance(dt, str) and ' ' in dt:
                d, t = dt.split(' ', 1)
                out['date'] = d.replace(':', '-')
                out['time'] = t
            # Camera / lens
            make = (tags.get('Make') or '').strip()
            model = (tags.get('Model') or '').strip()
            if make or model:
                out['camera'] = (make + ' ' + model).strip() if model and not model.startswith(make) else (model or make)
            lens = subtags.get('LensModel')
            if lens:
                out['lens'] = str(lens).strip()
            # Shooting settings
            fnum = _ratio(subtags.get('FNumber'))
            if fnum:
                out['aperture'] = 'f/' + (str(int(fnum)) if fnum == int(fnum) else str(round(fnum, 1)))
            exp = subtags.get('ExposureTime')
            if exp is not None:
                er = _ratio(exp)
                if er and er < 1:
                    out['shutter'] = '1/' + str(int(round(1 / er))) + 's'
                elif er:
                    out['shutter'] = str(round(er, 1)) + 's'
            iso = subtags.get('ISOSpeedRatings') or subtags.get('PhotographicSensitivity')
            if iso:
                out['iso'] = 'ISO ' + str(iso if not isinstance(iso, (list, tuple)) else iso[0])
            fl = _ratio(subtags.get('FocalLength'))
            if fl:
                out['focal'] = str(int(round(fl))) + 'mm'
            # GPS
            try:
                gps = exif.get_ifd(0x8825)
            except Exception:
                gps = None
            if gps:
                g = {GPSTAGS.get(k, k): v for k, v in gps.items()}
                lat = _gps_to_deg(g.get('GPSLatitude'), g.get('GPSLatitudeRef'))
                lon = _gps_to_deg(g.get('GPSLongitude'), g.get('GPSLongitudeRef'))
                if lat is not None and lon is not None:
                    out['lat'] = lat; out['lon'] = lon
    except OSError as e:             # missing, or not a photo: Pillow's error for that is one too
        logger.warning(f"reading the details failed {path}: {e}")
    except Exception as e:           # each image library raises its own kinds
        logger.warning(f"reading the details failed {path}: {e}", exc_info=True)
    return out
