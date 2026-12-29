"""Finding the photos in a folder, and which folders can't be used."""

import shutil
import tempfile
from collections import defaultdict
from pathlib import Path

from .export import is_inside
from .images import HAS_HEIF, HAS_RAWPY, HEIF_EXTS, RAW_EXTS, is_heif, is_raw
from .store import data_folder

# Where the page keeps its own files.
RECENTS_FILE = Path.home() / '.photo_curator_recents.json'
THUMB_DIR = Path(tempfile.gettempdir()) / 'photocurator_thumbs'
FACE_DIR = THUMB_DIR / 'faces'       # on their own, so that they can be deleted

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


def folder_problem(folder, cache=THUMB_DIR, recents=RECENTS_FILE):
    """Why this folder can't be used as a photo folder, or None. The app would
    write into it if its own cache, settings or data were in there."""
    if not folder:
        return None
    data = data_folder()
    if is_inside(data, folder):
        return (f'Photo Curator keeps its own data in {data}, which is in this folder, and it '
                'never writes to a photo folder. Please choose a more specific folder, or '
                'another data folder with PHOTOCURATOR_DATA.')
    if is_inside(cache, folder) or is_inside(recents, folder):
        return ('Photo Curator keeps its own settings or cache in this folder, and it '
                'never writes to a photo folder. Please choose a more specific folder.')
    return None


def delete_face_thumbnails():
    """Returns whether there were any."""
    if not FACE_DIR.exists():
        return False
    shutil.rmtree(FACE_DIR)
    return True
