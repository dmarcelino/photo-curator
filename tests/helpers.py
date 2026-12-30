"""Photos made in code, and small utilities shared by the tests."""

import io
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

RAW_SAMPLE = Path(__file__).parent / 'data' / 'panasonic-lx7.rw2'
OLD_SIG_CACHE = '.dedup_sig_cache.json'   # earlier versions left this in the photo folder


def scene(seed, size=(800, 600)):
    """A detailed, sharp picture. Each seed gives a different scene."""
    rng = np.random.default_rng(seed)
    layout = rng.integers(0, 255, (6, 8, 3), dtype=np.uint8)
    img = Image.fromarray(layout).resize(size, Image.Resampling.BICUBIC)
    return add_details(img, seed)


def add_details(img, seed, count=60, largest=80):
    """Draw random rectangles: sharp edges, for focus and ORB to find."""
    rng = np.random.default_rng(seed)
    img = img.copy()
    draw = ImageDraw.Draw(img)
    for _ in range(count):
        x, y = int(rng.integers(0, img.width)), int(rng.integers(0, img.height))
        w, h = (int(v) for v in rng.integers(5, largest, 2))
        draw.rectangle((x, y, x + w, y + h),
                       fill=tuple(int(v) for v in rng.integers(0, 255, 3)))
    return img


def blurred(img, radius=9):
    return img.filter(ImageFilter.GaussianBlur(radius))


# Writing HEIC crashes in a process that has also loaded OpenCV: each brings its
# own x265 encoder. The app only reads HEIC, so just the samples need this.
_WRITE_HEIC = """
import io, sys
import pillow_heif
from PIL import Image
pillow_heif.register_heif_opener()
img = Image.open(io.BytesIO(sys.stdin.buffer.read()))
# As bytes, or a rotation is not stored the way HEIC does it.
img.save(sys.argv[1], format='HEIF', quality=95, exif=img.getexif().tobytes())
"""


def save(path, img, taken=None, exif=None):
    """Save a photo. `taken` ('2024:06:01 12:00:00') sets both EXIF dates, the
    way a camera does."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if taken:
        exif = Image.Exif() if exif is None else exif
        exif[0x0132] = taken                      # DateTime
        exif.get_ifd(0x8769)[0x9003] = taken      # DateTimeOriginal
    options = {} if exif is None else {'exif': exif}
    if path.suffix.lower() in ('.heic', '.heif', '.hif'):
        png = io.BytesIO()
        img.save(png, format='PNG', **options)
        subprocess.run([sys.executable, '-c', _WRITE_HEIC, str(path)],
                       input=png.getvalue(), check=True)
        return path
    if path.suffix.lower() in ('.jpg', '.jpeg'):
        options['quality'] = 95
    if exif is not None and path.suffix.lower() in ('.tif', '.tiff'):
        options['exif'] = exif.tobytes()          # else Pillow leaves out DateTimeOriginal
    img.save(path, **options)
    return path


def raw_photo(path):
    """Put a copy of the real RAW sample at `path`."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    return Path(shutil.copyfile(RAW_SAMPLE, path))


def snapshot(folder):
    """{relative path: (modified, permissions, content)} of everything in the
    folder, hidden files and subfolders included, and of the folder itself."""
    folder = Path(folder)
    result = {}
    for p in [folder, *sorted(folder.rglob('*'))]:
        info = p.lstat()
        content = p.read_bytes() if p.is_file() else None
        result[p.relative_to(folder).as_posix()] = (info.st_mtime_ns, info.st_mode, content)
    return result


def names(paths):
    return [os.path.basename(str(p)) for p in paths]
