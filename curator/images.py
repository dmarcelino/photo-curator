"""images.py — RAW + HEIC photo support for Photo Curator.

Decodes camera RAW files (Canon CR2/CR3, Nikon NEF, Sony ARW, DNG, ...)
via rawpy/LibRaw.

Fast path: instead of demosaicing the sensor data, the full-size JPEG
preview that every camera embeds inside the RAW is extracted — roughly
50x faster on big files, and it carries the original EXIF (date, lens,
GPS, orientation). When no usable embedded preview exists, falls back
to a half-size rawpy demosaic.

HEIC/HEIF (iPhone, and Android phones that shoot HEIF) is handled by
pillow-heif, which registers itself as a Pillow plugin — so once imported,
Image.open() reads .heic like any other format, EXIF included. OpenCV
cannot decode HEIC, so the cv2 paths below route HEIC through Pillow.

If rawpy / pillow-heif aren't installed the rest of the app keeps working
for JPEGs; those files simply fail to load (the callers already tolerate
None / exceptions per file).
"""
import io
import logging
import os
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)

try:
    import rawpy
    HAS_RAWPY = True
except ImportError:          # pragma: no cover
    rawpy = None
    HAS_RAWPY = False

try:
    import pillow_heif
    pillow_heif.register_heif_opener()
    HAS_HEIF = True
except ImportError:          # pragma: no cover
    pillow_heif = None
    HAS_HEIF = False

# Load all of Pillow's formats now. It does that when it first needs them, but not safely
# for several threads: one of them can then be told that a good TIFF or WebP is no image.
Image.preinit()          # the usual formats first, the order that Pillow tries them in
Image.init()

# Pillow refuses images above twice this size, as a guard against files from
# strangers. Its default is too low for 200-megapixel phones; this matches
# OpenCV's limit, so every step reads the same photos.
Image.MAX_IMAGE_PIXELS = 2 ** 29

# Extensions handled by LibRaw. Kept lowercase; callers compare with .lower().
RAW_EXTS = {'.cr2', '.cr3', '.crw',          # Canon
            '.nef', '.nrw',                  # Nikon
            '.arw', '.srf', '.sr2',         # Sony
            '.dng',                          # Adobe / phones
            '.orf',                          # Olympus
            '.rw2',                          # Panasonic
            '.raf',                          # Fujifilm
            '.pef',                          # Pentax
            '.srw',                          # Samsung
            '.rwl', '.3fr', '.erf', '.mos'}  # Leica, Hasselblad, Epson, Leaf

# HEIF container formats — decoded via pillow-heif/libheif if installed.
# .heic/.heif = iPhone & Android stills, .hif = Canon/Sony HEIF.
HEIF_EXTS = {'.heic', '.heif', '.hif'}

# Previews smaller than this are tiny index thumbs — not worth using for
# sharpness/quality analysis; demosaic instead.
_MIN_PREVIEW_BYTES = 50_000


def is_raw(path) -> bool:
    return Path(str(path)).suffix.lower() in RAW_EXTS


def is_heif(path) -> bool:
    return Path(str(path)).suffix.lower() in HEIF_EXTS


def needs_jpeg_preview(path) -> bool:
    """True for formats no browser can render inline (RAW, and HEIC outside
    Safari) — the app serves a transcoded JPEG for these."""
    return is_raw(path) or is_heif(path)


def _embedded_jpeg(path):
    """JPEG bytes of the camera-embedded preview, or None."""
    if not HAS_RAWPY:
        return None
    try:
        with rawpy.imread(str(path)) as raw:
            thumb = raw.extract_thumb()
        if thumb.format == rawpy.ThumbFormat.JPEG and len(thumb.data) >= _MIN_PREVIEW_BYTES:
            return thumb.data
    except Exception as e:
        logger.debug(f"raw preview extract failed {path}: {e}")
    return None


def _demosaic_rgb(path, half=True):
    """Full RAW develop via LibRaw → RGB uint8 ndarray, or None."""
    if not HAS_RAWPY:
        return None
    try:
        with rawpy.imread(str(path)) as raw:
            return raw.postprocess(half_size=half, use_camera_wb=True,
                                   output_bps=8)
    except Exception as e:
        logger.warning(f"raw decode failed {path}: {e}")
        return None


# EXIF orientation for each of LibRaw's flip values (the same table LibRaw uses).
_FLIP_TO_EXIF = (1, 2, 4, 3, 5, 8, 6, 7)


def _preview_for_export(raw):
    """The embedded JPEG preview of an open RAW file, decoded and with its
    orientation in the EXIF, or None."""
    try:
        thumb = raw.extract_thumb()
        if thumb.format != rawpy.ThumbFormat.JPEG:
            return None
        img = Image.open(io.BytesIO(thumb.data))
        img.load()
    except Exception as e:
        logger.debug(f"raw preview not usable: {e}")
        return None
    turn = _missing_turn(img, raw.sizes)
    if turn is not None:
        img.getexif()[0x0112] = turn
    return img


def _missing_turn(preview, sizes):
    """The EXIF orientation that the preview of a RAW file needs but doesn't have, or None."""
    if preview.getexif().get(0x0112) is not None:
        return None
    # For a quarter turn, the shape tells if the camera has already done it.
    turned = (preview.width - preview.height) * (sizes.width - sizes.height) < 0
    return None if sizes.flip & 4 and turned else _FLIP_TO_EXIF[sizes.flip & 7]


def is_read_upright(path):
    """False for the few photos that imread_bgr() leaves lying on their side or upside
    down, so that a place in what it returns is somewhere else in the upright photo: a RAW
    file whose preview doesn't say that it has to be turned, a turned WebP file, and a photo
    that only says so in its XMP data. Goes by the content, because names can be wrong.
    Raises OSError if the photo can't be read."""
    if is_raw(path):
        data = _embedded_jpeg(path)
        if data is None:
            return True                  # LibRaw turns what it develops
        with rawpy.imread(str(path)) as raw, Image.open(io.BytesIO(data)) as preview:
            return _missing_turn(preview, raw.sizes) in (None, 1)
    with Image.open(path) as img:
        turn = img.getexif().get(0x0112, 1)
        if turn not in range(2, 9):
            return True
        if img.format == 'TIFF':
            return img.tag_v2.get(0x0112) == turn
        exif = Image.Exif()              # without what Pillow adds from the XMP data
        exif.load(img.info.get('exif', b''))
        return img.format != 'WEBP' and exif.get(0x0112) == turn


# Where the image of a RAW file comes from.
PREVIEW, DEVELOPED, ONLY_PREVIEW = 'preview', 'developed', 'only preview'


def open_raw_for_export(path, long_edge, box=None):
    """(image, where it comes from) of a RAW file, for an export of at most `long_edge`
    pixels. Slower than open_image_pil(), but with all the detail that size
    needs: the embedded preview if it is large enough, else the RAW data
    developed at full size. Raises OSError on failure.

    If only the part in `box` is needed, the whole image has to be larger. The box was made
    on what open_image_pil() returns, so if that is a preview of another shape than the
    developed image, it is ONLY_PREVIEW: the part would be somewhere else in the other."""
    if not HAS_RAWPY:
        raise OSError("rawpy is not installed, so RAW files can't be read")
    os.stat(path)     # says it better than LibRaw if the file is gone
    try:
        with rawpy.imread(str(path)) as raw:
            # LibRaw often counts a few more pixels than the camera's own JPEG
            # has, hence the 2% margin.
            width, height = raw.sizes.width, raw.sizes.height
            if raw.sizes.flip & 4:
                width, height = height, width
            if box:
                long_edge *= max(width, height) / max(box[2] * width, box[3] * height)
            wanted = 0.98 * min(long_edge, max(width, height))
            preview = _preview_for_export(raw)
            if preview is not None and max(preview.size) >= wanted:
                return preview, PREVIEW
            # Already upright, and in sRGB.
            img = Image.fromarray(raw.postprocess(use_camera_wb=True, output_bps=8))
        if box and preview is not None and _embedded_jpeg(path) is not None:
            shape = preview.width / preview.height
            if preview.getexif().get(0x0112, 1) >= 5:              # a quarter turn
                shape = 1 / shape
            if abs(shape / (img.width / img.height) - 1) > 0.01:
                return preview, ONLY_PREVIEW
        return img, DEVELOPED
    except rawpy.LibRawError as e:
        raise OSError("the file is damaged or not a supported RAW photo") from e


def open_image_pil(path):
    """RAW-aware replacement for PIL Image.open().

    For RAW files returns a PIL Image built from the embedded JPEG preview
    (EXIF preserved, so getexif()/exif_transpose keep working) or, failing
    that, a demosaiced render. Raises OSError on failure, matching
    Image.open() semantics so existing except blocks behave the same.
    """
    if is_heif(path) and not HAS_HEIF:
        raise OSError(f"pillow-heif not installed — cannot open HEIC file {path}")
    if not is_raw(path):
        img = Image.open(path)   # pillow-heif has registered .heic by now
        if img.format == 'TIFF':
            # Given a path, Pillow maps some uncompressed files into memory, and
            # scrambles those with a quarter turn in their EXIF.
            img.close()
            img = Image.open(io.BytesIO(Path(path).read_bytes()))
        return img
    if not HAS_RAWPY:
        raise OSError(f"rawpy not installed — cannot open RAW file {path}")
    data = _embedded_jpeg(path)
    if data is not None:
        try:
            return Image.open(io.BytesIO(data))
        except Exception as e:
            logger.info(f"raw preview can't be opened, so the photo is developed {path}: {e}")
    rgb = _demosaic_rgb(path)
    if rgb is None:
        raise OSError(f"could not decode RAW file {path}")
    return Image.fromarray(rgb)


def _decode(data, flag):
    """cv2.imdecode(), except that a JPEG whose end is missing, such as from a damaged memory
    card, still gives the part that is there. Newer versions of OpenCV
    refuse it, but not if it has an end marker. None if it can't be read."""
    img = cv2.imdecode(data, flag)
    if img is None and data[:2].tobytes() == b'\xff\xd8':
        img = cv2.imdecode(np.append(data, np.array([0xff, 0xd9], np.uint8)), flag)
    return img


def _imread(path, reduced_flag, full_flag):
    """cv2.imread(), except that it also opens paths with accents on Windows,
    where OpenCV can't. A flag of None is skipped. Returns None on failure."""
    try:
        data = np.fromfile(str(path), np.uint8)
        for flag in (reduced_flag, full_flag):
            img = _decode(data, flag) if flag is not None else None
            if img is not None:
                return img
    except (OSError, cv2.error) as e:    # missing, unreadable or empty
        logger.warning(f"image read failed {path}: {e}")
    return None


def imread_bgr(path, reduced=True):
    """RAW-aware replacement for cv2.imread(..., COLOR). Returns BGR or None.

    reduced=True decodes at ~1/2 resolution (matches IMREAD_REDUCED_COLOR_2)
    for speed; analysis code downscales further anyway.
    """
    if is_raw(path):
        data = _embedded_jpeg(path)
        if data is not None:
            flag = cv2.IMREAD_REDUCED_COLOR_2 if reduced else cv2.IMREAD_COLOR
            bgr = _decode(np.frombuffer(data, np.uint8), flag)
            if bgr is not None:
                return bgr
        rgb = _demosaic_rgb(path, half=reduced)
        return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR) if rgb is not None else None
    if is_heif(path):
        # cv2 has no HEIF decoder; go through Pillow and hand back BGR.
        try:
            img = Image.open(path)
            if reduced:
                img.thumbnail((img.width // 2, img.height // 2),
                              Image.Resampling.BILINEAR)
            return cv2.cvtColor(np.asarray(img.convert('RGB')),
                                cv2.COLOR_RGB2BGR)
        except Exception as e:
            logger.warning(f"heif decode failed {path}: {e}")
            return None
    return _imread(path, cv2.IMREAD_REDUCED_COLOR_2 if reduced else None,
                   cv2.IMREAD_COLOR)


def imread_gray(path, reduced=True):
    """RAW-aware replacement for cv2.imread(..., GRAYSCALE)."""
    if is_raw(path) or is_heif(path):
        bgr = imread_bgr(path, reduced=reduced)
        return cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if bgr is not None else None
    return _imread(path, cv2.IMREAD_REDUCED_GRAYSCALE_2 if reduced else None,
                   cv2.IMREAD_GRAYSCALE)
