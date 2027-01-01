"""export.py — turn selected photos into files for a specific use.

A profile says what to make: a JPEG that is ready to share, or an exact copy.
Every export goes to a new folder outside the photo folder: in an output folder that
the user chose, or in the downloads. Photos are only ever read.

Knows nothing about Flask or the page, so other front ends can use it too.
"""

import filecmp
import io
import logging
import os
import re
import shutil
import sys
import threading
import unicodedata
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image, ImageCms, UnidentifiedImageError

from . import images, paths, workers
from .brighter import Correction
from .crops import pixels as pixels_of
from .images import is_raw, open_image_pil

logger = logging.getLogger(__name__)


# --------------------------------------------------------------------------- #
#  Profiles
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Profile:
    id: str
    name: str                  # also part of the export folder's name
    description: str
    kind: str                  # 'jpeg' = convert, 'copy' = exact copy
    warning: str = ''
    # Only for kind 'jpeg':
    long_edge: int = 0         # longest side in pixels; never enlarged to it
    quality: int = 0
    subsampling: str = ''


PROFILES = {p.id: p for p in (
    Profile(id='whatsapp-hd', name='WhatsApp HD', kind='jpeg',
            description='JPEG of at most 4096 pixels, ready to share. '
                        'Location and other private details are removed.',
            long_edge=4096, quality=88, subsampling='4:4:4'),
    Profile(id='originals', name='Original files', kind='copy',
            description='Exact copies in their original format.',
            warning='These copies keep the GPS location and all other metadata.'),
)}


# --------------------------------------------------------------------------- #
#  Output folder
# --------------------------------------------------------------------------- #
def output_problem(output, photo_folder):
    """Why exports of `photo_folder` can't go to `output`, or None."""
    if not output:
        return 'Choose an output folder first.'
    if not os.path.isdir(output):
        return f'The output folder does not exist: {output}'
    if paths.is_inside(output, photo_folder):
        return ('The output folder is your photo folder, or lies inside it. Photo Curator '
                'never writes there. Please choose a folder outside it.')
    return None


def downloads_folder():
    """The user's folder for downloads, as the system has it. A browser can be set to use
    another one, but doesn't tell."""
    folder = Path.home() / 'Downloads'
    try:
        if os.name == 'nt':              # it can be moved to another drive
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows'
                                r'\CurrentVersion\Explorer\User Shell Folders') as key:
                value, _ = winreg.QueryValueEx(key, '{374DE290-123F-4565-9164-39C4925E467B}')
            folder = Path(os.path.expandvars(value))
        elif sys.platform != 'darwin':   # Linux: it often has a translated name
            config = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')
            found = re.search(r'^XDG_DOWNLOAD_DIR="(.+)"', (config / 'user-dirs.dirs').read_text(
                encoding='utf-8'), re.M)
            if found:
                folder = Path(found[1].replace('$HOME', str(Path.home())))
    except (OSError, ValueError):
        pass
    return folder


def dated_name():
    """How a folder in the downloads is called: `2026-12-29_Photo_Curator_Photos`."""
    return f'{date.today().isoformat()}_Photo_Curator_Photos'


def _new_folder(output, name):
    """Create a folder with this name, or the first free `… 2`, `… 3`."""
    n = 1
    while True:
        folder = Path(output) / (name if n == 1 else f'{name} {n}')
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            n += 1


# --------------------------------------------------------------------------- #
#  Converting one photo
# --------------------------------------------------------------------------- #
_SRGB = ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB'))
_SRGB_BYTES = _SRGB.tobytes()

NOTE_BAD_PROFILE = 'its colour profile could not be read, so it was treated as sRGB'
NOTE_DEVELOPED = ('developed from the RAW data, because the preview in the file is too small. '
                  "It can look different from the camera's own JPEG")
NOTE_ONLY_PREVIEW = ('its crop has fewer pixels than the RAW data could give, because the preview '
                     'on which you accepted it has another shape')
NOTE_NOT_CROPPED = 'its crop was not applied, because this is an exact copy'
NOTE_CHANGED = 'its crop was not applied, because the photo was changed since'
NOTE_NOT_BRIGHTENED = 'it was not brightened, because this is an exact copy'
NOTE_CHANGED_BRIGHTER = 'it was not brightened, because the photo was changed since'
NOTE_RENAMED = 'exported as {name}, because a better ranked photo has the same name'


_TRANSPOSE = {2: Image.Transpose.FLIP_LEFT_RIGHT, 3: Image.Transpose.ROTATE_180,
              4: Image.Transpose.FLIP_TOP_BOTTOM, 5: Image.Transpose.TRANSPOSE,
              6: Image.Transpose.ROTATE_270, 7: Image.Transpose.TRANSVERSE,
              8: Image.Transpose.ROTATE_90}


def _upright(img):
    """Apply the EXIF orientation. ImageOps.exif_transpose() would also write
    the EXIF anew, which fails if any other field in it is malformed."""
    img.load()      # first: for a TIFF, this already turns the image
    turn = _TRANSPOSE.get(img.getexif().get(0x0112))
    return img if turn is None else img.transpose(turn)


def _to_8_bit(img):
    """Scale 16-bit greyscale. Pillow's own conversion cuts off everything
    above 255 instead, which turns mid-grey white."""
    if not img.mode.startswith('I'):
        return img
    grey = np.asarray(img).astype(np.int64)
    scaled = Image.fromarray((np.clip(grey, 0, 65535) / 257 + 0.5).astype(np.uint8))
    transparent = img.info.get('transparency')      # PNG: one grey value
    if transparent is not None:
        scaled.putalpha(Image.fromarray(np.where(grey == transparent, 0, 255).astype(np.uint8)))
    return scaled


def _split_alpha(img):
    """The image as L, RGB or CMYK (or whatever else it was), and its
    transparency or None."""
    if img.has_transparency_data:
        img = img.convert('LA' if img.mode in ('1', 'L', 'LA', 'La') else 'RGBA')
        return img.convert(img.mode[:-1]), img.getchannel('A')
    if img.mode in ('P', '1'):
        return img.convert('RGB'), None
    return img, None


def _to_srgb(img, icc):
    """(RGB image, note). Without a usable profile, the photo counts as sRGB."""
    if not icc:
        return img.convert('RGB'), None
    try:
        source = ImageCms.ImageCmsProfile(io.BytesIO(icc))
        if img.mode == 'L' and source.profile.xcolor_space.strip() == 'RGB':
            img = img.convert('RGB')          # greyscale saved with a colour profile
        return ImageCms.profileToProfile(
            img, source, _SRGB, outputMode='RGB',
            renderingIntent=ImageCms.Intent.RELATIVE_COLORIMETRIC), None
    except (ImageCms.PyCMSError, OSError, TypeError, ValueError) as e:
        logger.warning(f'colour profile not used: {e}')
        return img.convert('RGB'), NOTE_BAD_PROFILE


def convert(path, profile, box=None, brighter=None):
    """(image, notes): the photo upright, in sRGB and within the profile's
    size. The image carries nothing over from the original but its pixels.
    With a `box`, in fractions of the upright photo, only that part of it. With a
    `brighter.Brighter`, its brighter version."""
    notes = []
    if is_raw(path):
        img, source = images.open_raw_for_export(path, profile.long_edge, box)
        if source != images.PREVIEW:
            notes.append(NOTE_DEVELOPED if source == images.DEVELOPED else NOTE_ONLY_PREVIEW)
    else:
        img = open_image_pil(path)
    with img:
        clean, note = _clean(img, box, brighter)
    if note:
        notes.append(note)
    return _reduced(clean, profile.long_edge), notes


def _clean(img, box, brighter=None):
    """(image, note): the pixels of an image, or of the part in `box`, upright and in sRGB."""
    if brighter:
        # What is dark depends on the whole photo, also for a part of it.
        whole, note = _clean(img, None)
        correction = Correction(brighter, whole)
        area = pixels_of(box, *whole.size) if box else (0, 0, *whole.size)
        clean = whole.crop(area) if box else whole
        correction.apply(clean, *area[:2])
        return clean, note
    icc = img.info.get('icc_profile')
    upright = _upright(img)
    if box:
        upright = upright.crop(pixels_of(box, *upright.size))
    pixels, alpha = _split_alpha(_to_8_bit(upright))
    pixels, note = _to_srgb(pixels, icc)
    # A new image, because Pillow would copy a comment along when saving. New
    # and white, for the transparent areas.
    clean = Image.new('RGB', pixels.size, 'white')
    clean.paste(pixels, mask=alpha)
    return clean, note


def _reduced(img, long_edge):
    scale = long_edge / max(img.size)
    if scale >= 1:
        return img
    return img.resize([max(1, round(side * scale)) for side in img.size],
                      Image.Resampling.LANCZOS)


def upright_in_srgb(path, long_edge, box=None, brighter=None):
    """A small copy of a photo, or of a part of it, that looks like in an export."""
    with open_image_pil(path) as img:
        enough = round(long_edge / max(box[2:] if box else (1,)))
        img.draft('RGB', (enough, enough))           # much faster for a large JPEG
        clean, _ = _clean(img, box, brighter)
    return _reduced(clean, long_edge)


def write_preview(path, dest, box, long_edge, brighter=None):
    """Write a small JPEG of a part of a photo, as an export would have it."""
    upright_in_srgb(path, long_edge, box, brighter).save(
        dest, format='JPEG', quality=85, icc_profile=_SRGB_BYTES)


def _write_jpeg(source, dest, profile, box=None, brighter=None):
    """Convert `source` into the file `dest`, and read it back. Returns notes."""
    img, notes = convert(source, profile, box, brighter)
    jpeg = io.BytesIO()       # not straight to disk: Pillow hides why a write failed
    img.save(jpeg, format='JPEG', quality=profile.quality,
             subsampling=profile.subsampling, icc_profile=_SRGB_BYTES)
    dest.write_bytes(jpeg.getbuffer())
    with Image.open(dest) as written:
        written.load()         # raises if the file is cut off
        if (written.format, written.size) != ('JPEG', img.size):
            raise OSError('the exported file is damaged')
    return notes


def _write_copy(source, dest):
    """Copy `source` to the file `dest`, and compare them. Leaves out the
    original's permissions: a locked file couldn't be renamed or removed."""
    shutil.copyfile(source, dest)
    info = os.stat(source)
    os.utime(dest, ns=(info.st_atime_ns, info.st_mtime_ns))
    filecmp.clear_cache()
    if not filecmp.cmp(source, dest, shallow=False):
        raise OSError('the copy differs from the original')
    return []


# --------------------------------------------------------------------------- #
#  Exporting a selection
# --------------------------------------------------------------------------- #
@dataclass
class ExportResult:
    folder: Optional[str]      # None if nothing was exported, or it is gone
    total: int
    exported: int
    stopped: bool
    failed: list               # [{'name': …, 'reason': …}]
    notes: list                # [{'name': …, 'note': …}], about exported photos


def _reason(error):
    if isinstance(error, FileNotFoundError):
        return 'the file is no longer there'
    if isinstance(error, UnidentifiedImageError):
        return 'the file is damaged or not a photo'
    return getattr(error, 'strerror', None) or str(error) or type(error).__name__


def _export_one(source, folder, rank, name, profile, crop, brighter):
    """Export one photo under its final `name`. Returns notes. If that fails, nothing is left."""
    partial = folder / f'.{rank:03d}.part'
    try:
        applied, not_applied = {}, []
        for what, accepted, exact_copy, changed in (
                ('box', crop, NOTE_NOT_CROPPED, NOTE_CHANGED),
                ('brighter', brighter, NOTE_NOT_BRIGHTENED, NOTE_CHANGED_BRIGHTER)):
            now = accepted.now() if accepted else None       # it can change during an export
            if now and profile.kind != 'copy':
                applied[what] = now
            elif accepted:
                not_applied.append(exact_copy if now else changed)
        if profile.kind == 'copy':
            notes = _write_copy(source, partial)
        else:
            notes = _write_jpeg(source, partial, profile, **applied)
        notes = [*notes, *not_applied]
        partial.rename(folder / name)
        return notes
    except Exception:
        try:
            partial.unlink()
        except OSError:           # never created, or the disk is gone
            pass
        raise


def names_for(paths, profile, original=False):
    """The name of the exported file of each photo, best photo first: its rank, and the photo's
    name with the extension that the profile gives it. With `original`, only that name. Then, of
    photos that would get the same name, the best keeps it, and each other one gets the first
    number after it that no file of the export has: `a 2.jpg`. Decided before anything is written,
    so the names don't depend on which photo is ready first, or fails."""
    own = [_own_name(source, profile) for source in paths]
    if not original:
        return [f'{rank:03d}_{name}' for rank, name in enumerate(own, 1)]
    taken, names = {_same_file(name) for name in own}, []
    first = {}                               # who keeps each name
    for place, name in enumerate(own):
        first.setdefault(_same_file(name), place)
    for place, name in enumerate(own):
        if first[_same_file(name)] != place:
            stem, extension = os.path.splitext(name)
            number = 2
            while _same_file(f'{stem} {number}{extension}') in taken:
                number += 1
            name = f'{stem} {number}{extension}'
            taken.add(_same_file(name))
        names.append(name)
    return names


def _own_name(source, profile):
    return source.name if profile.kind == 'copy' else f'{source.stem}.jpg'


def _same_file(name):
    """The same for names that are one file on macOS or Windows: they ignore the case, and the
    form in which an accent is written."""
    return unicodedata.normalize('NFC', name).casefold()


def export_photos(paths, photo_folder, output, profile,
                  on_progress=lambda done, total, name: None, should_stop=lambda: False,
                  crops=None, name=None, at_once=None, brighter=None, original_names=False):
    """Export `paths`, best photo first, to a new folder in `output`, called `name` or else
    after the photo folder and the profile: `Christmas - WhatsApp HD`. `crops` has the
    crops that the user accepted, {path: its pipeline.Accepted}, and `brighter` the same for
    brighter versions. Exact copies are never cropped or brightened, and the result says so.
    With `original_names`, the files have the names of the photos, as names_for() says, and the
    result names each photo that got a number.

    A photo gets its final name only once it is complete and checked, and one
    that fails doesn't stop the rest, unless the new folder itself is gone (an
    unplugged drive): then all that remain count as failed. Several photos are converted at
    the same time, which changes nothing in the files, and those in progress are finished
    when the user stops it. Copies are made one by one: the disk limits those, and several
    at a time took longer. Raises ValueError if `output` can't be used, and OSError if the
    new folder can't be created."""
    problem = output_problem(output, photo_folder)
    if problem:
        raise ValueError(problem)
    photos = os.path.basename(os.path.abspath(photo_folder)) or 'Photos'   # '' = a whole drive
    folder = _new_folder(output, name or f'{photos} - {profile.name}')
    paths, results, gone = list(map(Path, paths)), {}, threading.Event()
    crops, brighter = dict(crops or {}), dict(brighter or {})
    names = names_for(paths, profile, original_names)

    def export(rank):
        """In a worker thread. Each photo has its own files and its own entry in `results`,
        so that those that were in progress when the user stopped it count too."""
        if gone.is_set():
            results[rank] = 'the export folder is no longer there', []
        elif not should_stop():
            source = paths[rank - 1]
            try:
                results[rank] = None, _export_one(source, folder, rank, names[rank - 1], profile,
                                                  crops.get(str(source)),
                                                  brighter.get(str(source)))
            except Exception as e:        # each image library raises its own kinds
                logger.warning(f'export failed for {source}: {e}', exc_info=True)
                if not folder.is_dir():
                    gone.set()
                    results[rank] = 'the export folder is no longer there', []
                else:
                    results[rank] = _reason(e), []

    def watch(done, total, rank):
        if should_stop():
            raise workers.Stopped
        on_progress(done, total, paths[rank - 1].name)

    try:
        workers.for_each(range(1, len(paths) + 1), export, lambda rank, result: None, watch,
                         at_once or (1 if profile.kind == 'copy' else workers.photos_at_once()))
    except workers.Stopped:
        pass
    exported, failed, notes = 0, [], []
    for rank, (reason, new_notes) in sorted(results.items()):
        photo = paths[rank - 1].name
        if reason:
            failed.append({'name': photo, 'reason': reason})
        else:
            exported += 1
            if original_names and names[rank - 1] != _own_name(paths[rank - 1], profile):
                new_notes = [NOTE_RENAMED.format(name=names[rank - 1]), *new_notes]
            notes += [{'name': photo, 'note': note} for note in new_notes]
    if not exported:
        try:
            folder.rmdir()
        except OSError:               # the user put something in it, or it is gone
            pass
    return ExportResult(str(folder) if exported and folder.is_dir() else None, len(paths),
                        exported, len(results) < len(paths), failed, notes)
