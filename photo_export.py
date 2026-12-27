"""photo_export.py — turn selected photos into files for a specific use.

A profile says what to make: a JPEG that is ready to share, or an exact copy.
Every export goes to a new folder, in an output folder that the user chose
outside the photo folder. Photos are only ever read.

Knows nothing about Flask or the page, so other front ends can use it too.
"""

import filecmp
import io
import logging
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
from PIL import Image, ImageCms, UnidentifiedImageError

from raw_loader import is_raw, open_image_pil, open_raw_for_export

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
def is_inside(path, folder):
    """True if `path` is `folder` or lies in it. Asks the system whether two
    folders are the same one, so links and other spellings of a path (`photos`
    for `Photos` on macOS and Windows) count too. `path` need not exist."""
    current = os.path.realpath(path)
    while True:
        try:
            if os.path.samefile(current, folder):
                return True
        except OSError:       # missing
            pass
        parent = os.path.dirname(current)
        if parent == current:
            return False
        current = parent


def output_problem(output, photo_folder):
    """Why exports of `photo_folder` can't go to `output`, or None."""
    if not output:
        return 'Choose an output folder first.'
    if not os.path.isdir(output):
        return f'The output folder does not exist: {output}'
    if is_inside(output, photo_folder):
        return ('The output folder is your photo folder, or lies inside it. Photo Curator '
                'never writes there. Please choose a folder outside it.')
    return None


def _new_folder(output, photo_folder, profile):
    """Create `Christmas - WhatsApp HD`, or the first free `… 2`, `… 3`."""
    photos = os.path.basename(os.path.abspath(photo_folder)) or 'Photos'   # '' = a whole drive
    name, n = f'{photos} - {profile.name}', 1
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


def convert(path, profile):
    """(image, notes): the photo upright, in sRGB and within the profile's
    size. The image carries nothing over from the original but its pixels."""
    notes = []
    if is_raw(path):
        img, developed = open_raw_for_export(path, profile.long_edge)
        if developed:
            notes.append(NOTE_DEVELOPED)
    else:
        img = open_image_pil(path)
    with img:
        icc = img.info.get('icc_profile')
        pixels, alpha = _split_alpha(_to_8_bit(_upright(img)))
    pixels, note = _to_srgb(pixels, icc)
    if note:
        notes.append(note)

    # A new image, because Pillow would copy a comment along when saving. New
    # and white, for the transparent areas.
    clean = Image.new('RGB', pixels.size, 'white')
    clean.paste(pixels, mask=alpha)
    scale = profile.long_edge / max(clean.size)
    if scale < 1:
        clean = clean.resize([max(1, round(side * scale)) for side in clean.size],
                             Image.Resampling.LANCZOS)
    return clean, notes


def _write_jpeg(source, dest, profile):
    """Convert `source` into the file `dest`, and read it back. Returns notes."""
    img, notes = convert(source, profile)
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


def export_photos(paths, photo_folder, output, profile,
                  on_progress=lambda done, total, name: None, should_stop=lambda: False):
    """Export `paths`, best photo first, to a new folder in `output`.

    A photo gets its final name only once it is complete and checked, and one
    that fails doesn't stop the rest, unless the new folder itself is gone (an
    unplugged drive): then all that remain count as failed. Raises ValueError if `output` can't be
    used, and OSError if the new folder can't be created."""
    problem = output_problem(output, photo_folder)
    if problem:
        raise ValueError(problem)
    folder = _new_folder(output, photo_folder, profile)
    exported, stopped, failed, notes = 0, False, [], []
    for rank, source in enumerate(map(Path, paths), 1):
        if should_stop():
            stopped = True
            break
        on_progress(rank - 1, len(paths), source.name)
        partial = folder / f'.{rank:03d}.part'
        try:
            if profile.kind == 'copy':
                name, new_notes = source.name, _write_copy(source, partial)
            else:
                name, new_notes = f'{source.stem}.jpg', _write_jpeg(source, partial, profile)
            partial.rename(folder / f'{rank:03d}_{name}')
            exported += 1
            notes += [{'name': source.name, 'note': note} for note in new_notes]
        except Exception as e:        # each image library raises its own kinds
            logger.warning(f'export failed for {source}: {e}')
            if not folder.is_dir():
                failed += [{'name': Path(p).name, 'reason': 'the export folder is no longer there'}
                           for p in paths[rank - 1:]]
                break
            failed.append({'name': source.name, 'reason': _reason(e)})
            try:
                partial.unlink()
            except OSError:           # never created, or the disk is gone
                pass
    if not exported:
        try:
            folder.rmdir()
        except OSError:               # the user put something in it, or it is gone
            pass
    return ExportResult(str(folder) if exported and folder.is_dir() else None, len(paths),
                        exported, stopped, failed, notes)
