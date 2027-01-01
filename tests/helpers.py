"""Photos made in code, and small utilities shared by the tests."""

import functools
import hashlib
import io
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageCms, ImageDraw, ImageFilter, PngImagePlugin

RAW_SAMPLE = Path(__file__).parent / 'data' / 'panasonic-lx7.rw2'
OLD_SIG_CACHE = '.dedup_sig_cache.json'   # earlier versions left this in the photo folder


def scene(seed, size=(800, 600)):
    """A detailed, sharp picture. Each seed gives a different scene."""
    return _scene(seed, tuple(size)).copy()


# Drawn once per process: many tests ask for the same scenes.
@functools.lru_cache(maxsize=None)
def _scene(seed, size):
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


# What a photo was saved as, by everything that decides it. Many tests save the same photos, and
# encoding one, above all as HEIC, takes longer than writing the bytes again.
_saved = {}
_LARGEST_KEPT = 4_000_000     # pixels. A larger photo is encoded each time: that keeps the memory small.


def save(path, img, taken=None, exif=None):
    """Save a photo. `taken` ('2024:06:01 12:00:00') sets both EXIF dates, the
    way a camera does."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if taken:
        exif = Image.Exif() if exif is None else exif
        exif[0x0132] = taken                      # DateTime
        exif.get_ifd(0x8769)[0x9003] = taken      # DateTimeOriginal
    if img.width * img.height > _LARGEST_KEPT:
        return _encode(path, img, exif)
    key = (path.suffix.lower(), img.mode, img.size, hashlib.sha1(img.tobytes()).digest(),
           repr(img.getpalette()), repr(sorted(img.info.items())),
           None if exif is None else exif.tobytes())
    if key not in _saved:
        _saved[key] = _encode(path, img, exif).read_bytes()
    else:
        path.write_bytes(_saved[key])
    return path


def _encode(path, img, exif):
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


def srgb_profile():
    return ImageCms.ImageCmsProfile(ImageCms.createProfile('sRGB')).tobytes()


def display_p3_profile():
    """An sRGB profile with the primaries of Display P3. Both use the same curve."""
    icc = bytearray(srgb_profile())
    primaries = {b'rXYZ': (0.51512, 0.24120, -0.00105), b'gXYZ': (0.29198, 0.69225, 0.04189),
                 b'bXYZ': (0.15710, 0.06657, 0.78407)}
    for i in range(int.from_bytes(icc[128:132], 'big')):
        entry = 132 + 12 * i
        tag, offset = bytes(icc[entry:entry + 4]), int.from_bytes(icc[entry + 4:entry + 8], 'big')
        if tag in primaries:
            icc[offset + 8:offset + 20] = b''.join(
                round(v * 65536).to_bytes(4, 'big', signed=True) for v in primaries[tag])
    return bytes(icc)


def private_exif():
    exif = Image.Exif()
    exif[0x010E], exif[0x010F] = 'SECRET-description', 'SECRET-camera'
    exif.get_ifd(0x8769)[0xA434] = 'SECRET-lens'
    exif.get_ifd(0x8825).update({1: 'N', 2: (51.0, 1.0, 2.0), 0x1D: 'SECRET-gps'})
    return exif


def private_photo(path):
    """A photo with a marker text in every kind of metadata its format has."""
    xmp = b'<x:xmpmeta xmlns:x="adobe:ns:meta/">SECRET-xmp</x:xmpmeta>'
    options = {'exif': private_exif()}
    if path.suffix == '.jpg':
        options.update(comment=b'SECRET-comment', xmp=xmp, icc_profile=srgb_profile())
    elif path.suffix == '.png':
        text = PngImagePlugin.PngInfo()
        text.add_text('Comment', 'SECRET-comment')
        text.add_itxt('XML:com.adobe.xmp', xmp.decode())
        options['pnginfo'] = text
    elif path.suffix == '.webp':
        options['xmp'] = xmp
    scene(1, (200, 150)).save(path, **options)
    if path.suffix == '.jpg':       # Pillow can't write IPTC, so add it by hand
        iptc = b'\x1c\x02\x78' + (11).to_bytes(2, 'big') + b'SECRET-iptc'
        block = (b'Photoshop 3.0\x008BIM\x04\x04\x00\x00' + len(iptc).to_bytes(4, 'big')
                 + iptc + b'\x00' * (len(iptc) % 2))
        data = path.read_bytes()
        path.write_bytes(data[:2] + b'\xff\xed' + (len(block) + 2).to_bytes(2, 'big')
                         + block + data[2:])
    return path


def raw_photo(path):
    """Put a copy of the real RAW sample at `path`."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    return Path(shutil.copyfile(RAW_SAMPLE, path))


def link_to(link, folder):
    """Make a link to a folder, or skip the test: Windows doesn't let everyone do it."""
    import pytest                    # the demo and the smoke test of a bundle use this file without it
    try:
        link.symlink_to(folder, target_is_directory=True)
    except OSError:
        pytest.skip('this system does not allow creating symlinks')
    return link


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


def wait_until(ready, about=None, seconds=60):
    """Wait until `ready()` is true. If that takes too long, the message says what is known
    `about` it by then."""
    deadline = time.monotonic() + seconds
    while not ready():
        assert time.monotonic() < deadline, f'not ready after {seconds} seconds: {about}'
        time.sleep(0.01)


def the_entry(caplog, module):
    """The only entry of a module in the log."""
    (entry,) = [r for r in caplog.records if r.name == module]
    return entry


def names(paths):
    return [os.path.basename(str(p)) for p in paths]


def selected(document):
    """The names in the TOP N of what `run --json` wrote, best first."""
    return [p['name'] for p in sorted((p for p in document['photos'] if p['rank']),
                                      key=lambda p: p['rank'])]
