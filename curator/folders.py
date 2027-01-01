"""Finding the photos in a folder, and which folders can't be used."""

import os
import shutil
from collections import defaultdict
from pathlib import Path

from . import paths
from .images import HAS_HEIF, HAS_RAWPY, HEIF_EXTS, RAW_EXTS, is_heif, is_raw

IMG_EXTS = {'.jpg', '.jpeg', '.png', '.tif', '.tiff', '.bmp', '.webp'}
if HAS_RAWPY:
    IMG_EXTS |= RAW_EXTS
if HAS_HEIF:
    IMG_EXTS |= HEIF_EXTS


def collapse_raw_jpg_pairs(paths, prefer):
    """Collapse RAW+JPG pairs of the SAME frame (same folder + same filename
    stem, e.g. IMG_0001.CR2 + IMG_0001.JPG) down to one file.
    prefer: 'raw' keeps the RAW, 'jpg' keeps the JPG; anything else = no-op.
    Returns (paths, pairs_collapsed); original order is preserved."""
    if prefer not in ('raw', 'jpg'):
        return paths, 0
    groups = defaultdict(list)
    for p in paths:
        pp = Path(p)
        groups[(str(pp.parent), pp.stem.lower())].append(p)
    keep, collapsed = set(), 0
    for g in groups.values():
        raws = [p for p in g if is_raw(p)]
        others = [p for p in g if not is_raw(p)]
        if raws and others:
            keep.update(map(str, raws if prefer == 'raw' else others))
            collapsed += 1
        else:
            keep.update(map(str, g))
    return [p for p in paths if str(p) in keep], collapsed


def fmt_of(path):
    """Display format of a file: 'CR2', 'NEF', 'JPG', ... ('.jpeg' -> 'JPG')."""
    ext = Path(str(path)).suffix.lstrip('.').upper()
    return 'JPG' if ext == 'JPEG' else ext


def ftype_label(ftype):
    """Human label for a file-type filter value ('ext:nef' -> 'NEF')."""
    return ftype[4:].upper() if str(ftype).startswith('ext:') else str(ftype).upper()


def filter_ftype(paths, ftype):
    """Keep only the selected file type.
    'raw' = any RAW, 'heic' = any HEIF, 'jpg' = everything else,
    'ext:nef' = that exact format, 'all'/empty = no filtering."""
    if ftype == 'raw':
        return [p for p in paths if is_raw(p)]
    if ftype == 'heic':
        return [p for p in paths if is_heif(p)]
    if ftype == 'jpg':
        return [p for p in paths if not is_raw(p) and not is_heif(p)]
    if str(ftype).startswith('ext:'):
        want = ftype[4:].lower()
        return [p for p in paths
                if Path(str(p)).suffix.lstrip('.').lower() == want
                or (want == 'jpg' and Path(str(p)).suffix.lower() == '.jpeg')]
    return paths


def list_images(folder):
    p = Path(folder)
    if not p.is_dir():
        return []
    return sorted(f for f in p.iterdir()
                  if f.is_file() and f.suffix.lower() in IMG_EXTS
                  # Skip macOS AppleDouble sidecars (._foo.jpg) and hidden files —
                  # they aren't real images and break decoding/thumbnails.
                  and not f.name.startswith('._')
                  and not f.name.startswith('.'))


def folder_problem(folder):
    """Why this folder can't be used as a photo folder, or None. Besides one that doesn't exist,
    that is one with the app's own cache, settings or data, because the app writes there."""
    if not folder or not isinstance(folder, str):
        return 'Say which folder'
    if not os.path.isdir(folder):
        return f'The photo folder does not exist: {folder}'
    data = paths.data_folder()
    if paths.is_inside(data, folder):
        return (f'Photo Curator keeps its own data in {data}, which is in this folder, and it '
                'never writes to a photo folder. Please choose a more specific folder, or '
                'another data folder with PHOTOCURATOR_DATA.')
    if (paths.is_inside(paths.cache_folder(), folder)
            or paths.is_inside(paths.recents_file(), folder)):
        return ('Photo Curator keeps its own settings or cache in this folder, and it '
                'never writes to a photo folder. Please choose a more specific folder.')
    return None


def same_folder(a, b):
    """Whether two names are of the same folder: also with a separator at the end, through a link,
    or in another case where the system ignores it. It looks where they point to now, so for a
    folder of earlier, give its realpath() of then. Names that are equal are not looked up. A
    folder that is gone only has the one name, and no name is no folder."""
    if not a or not b:
        return False
    a, b = str(a), str(b)
    if a == b:
        return True
    try:
        # realpath() keeps the case of the name as it was typed, so the system has to compare too.
        return os.path.realpath(a) == os.path.realpath(b) or os.path.samefile(a, b)
    except (OSError, ValueError):            # one is gone, or no folder can have such a name
        return False


def delete_face_thumbnails():
    """Returns whether there were any. Raises an OSError, and deletes nothing, if the cache folder
    or the one in it for faces is a link or belongs to someone else: what is in there can be
    anything."""
    faces = paths.face_folder()
    for folder in (faces.parent, faces):
        try:
            paths.check_own(folder)
        except FileNotFoundError:
            return False
        except OSError as e:
            raise OSError(f'{folder} was left as it is, because {e.strerror or e}') from e
    shutil.rmtree(faces)
    return True
