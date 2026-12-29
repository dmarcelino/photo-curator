"""Making a shareable JPEG: size, rotation, colours, and nothing private in it."""

import io

import numpy as np
import pytest
from helpers import RAW_SAMPLE, raw_photo, save, scene
from PIL import Image, ImageCms, ImageDraw, ImageOps, PngImagePlugin

from curator import export as export_module
from curator import crops, images
from curator.export import NOTE_BAD_PROFILE, NOTE_DEVELOPED, PROFILES, convert

WHATSAPP = PROFILES['whatsapp-hd']
ORANGE = (230, 120, 20)


def close(rgb, expected, tolerance=3):
    return np.abs(np.asarray(rgb, dtype=int) - expected).max() <= tolerance


def exported(path, tmp_path):
    """The photo as the WhatsApp HD profile writes it, opened again, and notes."""
    dest = tmp_path / 'exported.jpg'
    notes = export_module._write_jpeg(path, dest, WHATSAPP)
    return Image.open(dest), notes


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


# ------------------------------------------------------------------ size and kind

def test_the_profiles():
    assert list(PROFILES) == ['whatsapp-hd', 'originals']      # the first is the default
    assert all(p.name and p.description for p in PROFILES.values())
    assert 'GPS' in PROFILES['originals'].warning and not WHATSAPP.warning


@pytest.mark.parametrize('size, expected', [
    ((6000, 4000), (4096, 2731)), ((4000, 6000), (2731, 4096)), ((1600, 1200), (1600, 1200)),
    ((4096, 100), (4096, 100)), ((9000, 1), (4096, 1))])
def test_size(tmp_path, size, expected):
    photo = save(tmp_path / 'a.jpg', Image.new('RGB', size, ORANGE))
    img, notes = exported(photo, tmp_path)
    assert (img.format, img.size, notes) == ('JPEG', expected, [])


def test_quality_and_full_colour_detail(tmp_path):
    img, _ = exported(save(tmp_path / 'a.png', scene(1)), tmp_path)
    reference = io.BytesIO()
    scene(1).save(reference, 'JPEG', quality=88, subsampling='4:4:4')
    expected = Image.open(reference)
    assert img.quantization == expected.quantization
    assert [component[1:3] for component in img.layer] == [(1, 1)] * 3       # 4:4:4


@pytest.mark.parametrize('ext', ['jpg', 'png', 'tif', 'bmp', 'webp', 'heic', 'rw2'])
def test_every_format_becomes_a_jpeg(tmp_path, ext):
    path = tmp_path / f'a.{ext}'
    raw_photo(path) if ext == 'rw2' else save(path, Image.new('RGB', (400, 300), ORANGE))
    img, notes = exported(path, tmp_path)
    assert (img.format, img.mode, notes) == ('JPEG', 'RGB', [])
    if ext != 'rw2':
        assert img.size == (400, 300) and close(img.getpixel((200, 150)), ORANGE, 6)


@pytest.mark.parametrize('ext', ['jpg', 'png', 'tif', 'webp', 'heic'])
@pytest.mark.parametrize('orientation', range(1, 9))
def test_every_orientation_comes_out_upright(tmp_path, ext, orientation):
    if ext == 'heic' and orientation not in (1, 6):
        pytest.skip('one turned HEIC is enough: each one takes a process to make')
    upright = Image.new('RGB', (400, 200), 'black')
    draw = ImageDraw.Draw(upright)
    draw.rectangle((0, 0, 100, 50), fill='red')            # top left
    draw.rectangle((300, 150, 400, 200), fill='blue')      # bottom right
    # The way a camera stores it, for a viewer to undo.
    undo = {1: None, 2: Image.Transpose.FLIP_LEFT_RIGHT, 3: Image.Transpose.ROTATE_180,
            4: Image.Transpose.FLIP_TOP_BOTTOM, 5: Image.Transpose.TRANSPOSE,
            6: Image.Transpose.ROTATE_90, 7: Image.Transpose.TRANSVERSE,
            8: Image.Transpose.ROTATE_270}[orientation]
    stored = upright if undo is None else upright.transpose(undo)
    exif = Image.Exif()
    exif[0x0112] = orientation
    img, _ = exported(save(tmp_path / f'a.{ext}', stored, exif=exif), tmp_path)
    assert img.size == (400, 200)
    assert close(img.getpixel((40, 20)), (255, 0, 0), 12)
    assert close(img.getpixel((360, 180)), (0, 0, 255), 12)
    assert close(img.getpixel((360, 20)), (0, 0, 0), 12)
    assert img.getexif().get(0x0112) is None


@pytest.mark.parametrize('mode', ['L', 'I;16', 'CMYK', 'RGBA', 'RGB'])
@pytest.mark.parametrize('orientation, turned', [(1, False), (3, False), (6, True), (8, True)])
def test_a_turned_tiff_is_not_scrambled(tmp_path, mode, orientation, turned):
    """Pillow reads some uncompressed TIFFs in a way that ignores the turn."""
    left_half_dark = np.full((200, 300), 255, dtype=np.uint8)
    left_half_dark[:, :150] = 0
    img = Image.fromarray(left_half_dark)
    if mode == 'I;16':
        img = Image.fromarray(left_half_dark.astype('<u2') * 257)
    elif mode == 'CMYK':
        img = Image.merge('CMYK', [Image.new('L', img.size)] * 3 + [ImageOps.invert(img)])
    else:
        img = img.convert(mode)
    img.save(tmp_path / 'scan.tif', tiffinfo={0x0112: orientation, 278: 200})      # one strip
    result, _ = exported(tmp_path / 'scan.tif', tmp_path)
    assert result.size == ((200, 300) if turned else (300, 200))
    w, h = result.size
    dark, light = {1: ((.2, .5), (.8, .5)), 3: ((.8, .5), (.2, .5)),
                   6: ((.5, .2), (.5, .8)), 8: ((.5, .8), (.5, .2))}[orientation]
    assert close(result.getpixel((int(w * dark[0]), int(h * dark[1]))), (0, 0, 0), 6)
    assert close(result.getpixel((int(w * light[0]), int(h * light[1]))), (255,) * 3, 6)


def test_malformed_exif_does_not_stop_a_turned_photo(tmp_path):
    exif = Image.Exif()
    exif[0x0112], exif[0x010F] = 6, 'x' * 8
    data = save(tmp_path / 'a.jpg', Image.new('RGB', (400, 200), ORANGE), exif=exif).read_bytes()
    # Make the text (a tag 0x010F entry) pose as XResolution, which must be a number.
    entry = data.index(b'\x01\x0f\x00\x02') if b'Exif\0\0MM' in data else data.index(b'\x0f\x01\x02\x00')
    tag = b'\x01\x1a' if b'Exif\0\0MM' in data else b'\x1a\x01'
    (tmp_path / 'a.jpg').write_bytes(data[:entry] + tag + data[entry + 2:])
    img, notes = exported(tmp_path / 'a.jpg', tmp_path)
    assert (img.size, notes) == ((200, 400), [])


def test_a_200_megapixel_photo(tmp_path):
    photo = tmp_path / 'phone.jpg'
    Image.new('L', (16320, 12240), 128).save(photo)
    img, notes = exported(photo, tmp_path)
    assert (img.size, notes) == ((4096, 3072), [])


# ------------------------------------------------------------------------ colours

def test_display_p3_is_converted(tmp_path):
    photo = tmp_path / 'iphone.png'
    Image.new('RGB', (64, 64), (200, 60, 50)).save(photo, icc_profile=display_p3_profile())
    img, notes = exported(photo, tmp_path)
    assert close(img.getpixel((32, 32)), (217, 42, 39)) and notes == []
    result = ImageCms.ImageCmsProfile(io.BytesIO(img.info['icc_profile']))
    assert 'sRGB' in ImageCms.getProfileDescription(result)


def test_without_a_profile_colours_stay_the_same(tmp_path):
    img, notes = exported(save(tmp_path / 'a.png', Image.new('RGB', (64, 64), (200, 60, 50))), tmp_path)
    assert close(img.getpixel((32, 32)), (200, 60, 50)) and notes == []
    assert img.info['icc_profile']


@pytest.mark.parametrize('icc', [b'not a profile', srgb_profile()[:300]])
def test_a_damaged_profile_is_mentioned(tmp_path, icc):
    photo = tmp_path / 'a.jpg'
    Image.new('RGB', (64, 64), (200, 60, 50)).save(photo, quality=95, icc_profile=icc)
    img, notes = exported(photo, tmp_path)
    assert close(img.getpixel((32, 32)), (200, 60, 50)) and notes == [NOTE_BAD_PROFILE]


def test_greyscale_with_a_colour_profile(tmp_path):
    photo = tmp_path / 'a.jpg'
    Image.new('L', (64, 64), 128).save(photo, quality=95, icc_profile=srgb_profile())
    img, notes = exported(photo, tmp_path)
    assert close(img.getpixel((32, 32)), (128, 128, 128)) and notes == []


def test_cmyk(tmp_path):
    photo = tmp_path / 'print.jpg'
    Image.new('CMYK', (64, 64), (0, 255, 255, 0)).save(photo, quality=95)
    img, notes = exported(photo, tmp_path)
    assert img.mode == 'RGB' and close(img.getpixel((32, 32)), (255, 0, 0), 6) and notes == []


@pytest.mark.parametrize('mode', ['RGBA', 'LA', 'P', 'RGB'])
def test_transparent_areas_become_white(tmp_path, mode):
    photo, options = tmp_path / 'logo.png', {}
    if mode in ('RGBA', 'LA'):
        see_through, solid = (0,) * len(mode), (90,) * (len(mode) - 1) + (255,)
        img = Image.new(mode, (64, 64), solid)
    else:       # one colour stands for transparent
        see_through, solid = (0, 1) if mode == 'P' else ((1, 2, 3), (90, 90, 90))
        img = Image.new(mode, (64, 64), solid)
        if mode == 'P':
            img.putpalette([1, 2, 3, 90, 90, 90])
        options['transparency'] = see_through
    img.paste(see_through, (0, 0, 32, 64))
    img.save(photo, **options)
    result, _ = exported(photo, tmp_path)
    assert close(result.getpixel((10, 32)), (255, 255, 255))
    assert close(result.getpixel((54, 32)), (90, 90, 90))


def test_half_transparent_is_blended_with_white(tmp_path):
    photo = tmp_path / 'glass.png'
    Image.new('RGBA', (64, 64), (0, 0, 0, 128)).save(photo)
    assert close(exported(photo, tmp_path)[0].getpixel((32, 32)), (127, 127, 127))


@pytest.mark.parametrize('ext, kind', [('png', '<u2'), ('tif', '<u2'), ('tif', '>u2')])
def test_16_bit_greyscale_keeps_its_tones(tmp_path, ext, kind):
    tones = np.repeat(np.array([[0, 10000, 40000, 65535]], dtype=kind), 16, axis=1)
    photo = tmp_path / f'scan.{ext}'
    Image.fromarray(np.repeat(tones, 64, axis=0)).save(photo)
    img, _ = exported(photo, tmp_path)
    for x, tone in ((8, 0), (24, 39), (40, 156), (56, 255)):
        assert close(img.getpixel((x, 32)), (tone,) * 3)


def test_16_bit_greyscale_with_transparency(tmp_path):
    grey = np.full((64, 64), 40000, dtype='<u2')
    grey[:, :32] = 5
    Image.fromarray(grey).save(tmp_path / 'scan.png', transparency=5)
    img, _ = exported(tmp_path / 'scan.png', tmp_path)
    assert close(img.getpixel((10, 32)), (255,) * 3) and close(img.getpixel((54, 32)), (156,) * 3)


# ----------------------------------------------------------------------- metadata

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


@pytest.mark.parametrize('ext, markers', [
    ('jpg', ('description', 'camera', 'lens', 'gps', 'xmp', 'iptc', 'comment')),
    ('png', ('description', 'camera', 'lens', 'gps', 'xmp', 'comment')),
    ('webp', ('description', 'camera', 'lens', 'gps', 'xmp')),
    ('tif', ('description', 'camera'))])
def test_no_metadata_is_exported(tmp_path, ext, markers):
    photo = private_photo(tmp_path / f'a.{ext}')
    original = photo.read_bytes()
    for marker in markers:
        assert b'SECRET-' + marker.encode() in original       # or this proves nothing
    img, _ = exported(photo, tmp_path)
    data = (tmp_path / 'exported.jpg').read_bytes()
    assert b'SECRET' not in data and b'Exif' not in data and b'http://ns.adobe.com' not in data
    assert set(img.info) == {'jfif', 'jfif_version', 'jfif_unit', 'jfif_density', 'icc_profile'}
    assert {marker for marker, _ in img.applist} == {'APP0', 'APP2'}       # JFIF and colour


def test_raw_metadata_is_not_exported(tmp_path):
    assert b'Panasonic' in RAW_SAMPLE.read_bytes()
    exported(RAW_SAMPLE, tmp_path)
    data = (tmp_path / 'exported.jpg').read_bytes()
    assert b'Panasonic' not in data and b'DMC-LX7' not in data and b'Exif' not in data


# ---------------------------------------------------------------------------- RAW

class FakeRaw:
    """An open 24-megapixel RAW file with the given preview."""
    def __init__(self, preview, flip=0, exif=None, sensor=(6016, 4016)):
        self.sizes = type('Sizes', (), {'width': sensor[0], 'height': sensor[1], 'flip': flip})
        self.preview, self.exif = preview, exif

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def extract_thumb(self):
        if self.preview is None:
            raise images.rawpy.LibRawNoThumbnailError(b'no thumbnail')
        jpeg = io.BytesIO()
        self.preview.save(jpeg, 'JPEG', quality=95, **({'exif': self.exif} if self.exif else {}))
        return type('Thumb', (), {'format': images.rawpy.ThumbFormat.JPEG,
                                  'data': jpeg.getvalue()})

    def postprocess(self, **options):
        assert not options.get('half_size')
        shape = (self.sizes.height, self.sizes.width)
        if self.sizes.flip & 4:
            shape = shape[::-1]
        return np.full((*shape, 3), ORANGE, dtype=np.uint8)


@pytest.fixture
def raw_file(tmp_path, monkeypatch):
    path = tmp_path / 'a.nef'
    path.touch()

    def arrange(*args, **options):
        monkeypatch.setattr(images.rawpy, 'imread', lambda p: FakeRaw(*args, **options))
        return path
    return arrange


@pytest.mark.parametrize('preview, developed', [
    ((6000, 4000), False), ((4096, 2731), False), ((4016, 2678), False),     # 2% below 4096
    ((4000, 2667), True), ((1620, 1080), True), (None, True)])
def test_raw_is_developed_when_the_preview_is_too_small(raw_file, preview, developed):
    path = raw_file(preview and Image.new('RGB', preview, 'blue'))
    img, notes = convert(path, WHATSAPP)
    assert max(img.size) == (4096 if developed else min(4096, preview[0]))
    assert close(img.getpixel((9, 9)), ORANGE if developed else (0, 0, 255))
    assert notes == ([NOTE_DEVELOPED] if developed else [])


def test_a_small_sensor_needs_only_a_small_preview(raw_file):
    path = raw_file(Image.new('RGB', (2976, 1984), 'blue'), sensor=(3008, 2008))
    img, notes = convert(path, WHATSAPP)
    assert (img.size, notes) == ((2976, 1984), [])


def test_a_damaged_preview_is_not_used(raw_file, monkeypatch):
    path = raw_file(Image.new('RGB', (6000, 4000), 'blue'))
    monkeypatch.setattr(FakeRaw, 'extract_thumb', lambda self: type('Thumb', (), {
        'format': images.rawpy.ThumbFormat.JPEG, 'data': b'\xff\xd8 cut off'}))
    assert convert(path, WHATSAPP)[1] == [NOTE_DEVELOPED]


def marked(size):
    """Blue, with an orange top left corner."""
    img = Image.new('RGB', size, 'blue')
    img.paste(ORANGE, (0, 0, size[0] // 4, size[1] // 4))
    return img


@pytest.mark.parametrize('flip, undo', [
    (0, None), (3, Image.Transpose.ROTATE_180),
    (5, Image.Transpose.ROTATE_270), (6, Image.Transpose.ROTATE_90)])
def test_a_preview_without_orientation_follows_the_raw_file(raw_file, flip, undo):
    upright = marked((2800, 4200) if flip & 4 else (4200, 2800))
    path = raw_file(upright if undo is None else upright.transpose(undo), flip=flip)
    img, _ = convert(path, WHATSAPP)
    assert (img.height > img.width) == bool(flip & 4)
    assert close(img.getpixel((50, 50)), ORANGE)


def test_a_preview_that_is_already_upright_is_not_turned_again(raw_file):
    img, _ = convert(raw_file(marked((2800, 4200)), flip=6), WHATSAPP)
    assert img.height > img.width and close(img.getpixel((50, 50)), ORANGE)


def test_a_previews_own_orientation_wins(raw_file):
    exif = Image.Exif()
    exif[0x0112] = 6
    sideways = marked((2800, 4200)).transpose(Image.Transpose.ROTATE_90)
    img, _ = convert(raw_file(sideways, flip=5, exif=exif), WHATSAPP)
    assert img.height > img.width and close(img.getpixel((50, 50)), ORANGE)


def test_the_real_raw_sample(monkeypatch):
    img, notes = convert(RAW_SAMPLE, WHATSAPP)
    assert (img.size, notes) == ((1920, 1920), [])
    monkeypatch.setattr(images, '_preview_for_export', lambda raw: None)
    developed, notes = convert(RAW_SAMPLE, WHATSAPP)
    assert (developed.size, notes) == ((1384, 1384), [NOTE_DEVELOPED])
    # The same picture, not just any pixels.
    small = [np.asarray(i.resize((32, 32)), dtype=float).ravel() for i in (img, developed)]
    assert np.corrcoef(*small)[0, 1] > 0.8


def test_analysis_never_develops_at_full_size(tmp_path, monkeypatch, cull, dedup, rank):
    monkeypatch.setattr(images, 'open_raw_for_export', None)
    sizes = []
    demosaic = images._demosaic_rgb
    monkeypatch.setattr(images, '_demosaic_rgb',
                        lambda path, half=True: sizes.append(half) or demosaic(path, half))
    raw_photo(tmp_path / 'a.rw2')
    assert cull(tmp_path) and dedup(tmp_path) == rank(tmp_path) == ['a.rw2']
    assert sizes == []                 # the preview was enough


# --------------------------------------------------------------------- accepted crops

CLOSER = (0.2, 0.1, 1 / 1.4, 1 / 1.4)


@pytest.mark.parametrize('size, box, expected', [
    ((7728, 5152), CLOSER, (4096, 2731)), ((5472, 3648), CLOSER, (3909, 2606)),
    ((1600, 1200), CLOSER, (1143, 857)), ((6000, 4000), (0.3, 0, 4 / 9, 1), (2667, 4000)),
    ((6000, 4000), (0, 0, 1, 1), (4096, 2731))])
def test_the_size_of_a_crop(tmp_path, size, box, expected):
    photo = save(tmp_path / 'a.jpg', Image.new('RGB', size, ORANGE))
    img, notes = convert(photo, WHATSAPP, box)
    assert notes == [] and np.abs(np.subtract(img.size, expected)).max() <= 1


@pytest.mark.parametrize('ext', ['jpg', 'png', 'tif', 'heic'])
@pytest.mark.parametrize('orientation', range(1, 9))
def test_a_crop_of_every_orientation(tmp_path, ext, orientation):
    """The same part as of the upright photo that the page shows."""
    exif = Image.Exif()
    exif[0x0112] = orientation
    path = save(tmp_path / f'a.{ext}', scene(3, (640, 400)), exif=exif)
    whole, _ = convert(path, WHATSAPP)
    assert (whole.height > whole.width) == (orientation >= 5)
    img, _ = convert(path, WHATSAPP, (0.1, 0.3, 0.5, 0.6))
    assert img.tobytes() == whole.crop(crops.pixels((0.1, 0.3, 0.5, 0.6), *whole.size)).tobytes()


def test_the_colours_and_metadata_of_a_crop(tmp_path):
    photo = private_photo(tmp_path / 'a.jpg')
    whole, _ = exported(photo, tmp_path)
    export_module._write_jpeg(photo, tmp_path / 'crop.jpg', WHATSAPP, (0.5, 0.5, 0.5, 0.5))
    data = (tmp_path / 'crop.jpg').read_bytes()
    assert b'SECRET' not in data and b'Exif' not in data
    img = Image.open(tmp_path / 'crop.jpg')
    assert set(img.info) == set(whole.info) and img.size == (100, 75)
    p3 = Image.new('RGB', (400, 300), ORANGE)
    p3.save(tmp_path / 'p3.png', icc_profile=display_p3_profile())
    whole, _ = convert(tmp_path / 'p3.png', WHATSAPP)
    part, _ = convert(tmp_path / 'p3.png', WHATSAPP, CLOSER)
    assert part.getpixel((9, 9)) == whole.getpixel((9, 9)) != ORANGE


@pytest.mark.parametrize('mode', ['RGBA', 'P'])
def test_a_crop_with_transparency(tmp_path, mode):
    img = Image.new('RGBA', (400, 300), (0, 0, 255, 255))
    img.paste((0, 0, 0, 0), (200, 0, 400, 300))
    img.convert(mode).save(tmp_path / 'a.png')
    part, _ = convert(tmp_path / 'a.png', WHATSAPP, (0.25, 0, 0.5, 1))
    assert close(part.getpixel((50, 50)), (0, 0, 255)) and close(part.getpixel((150, 50)),
                                                                 (255, 255, 255))


class PreparedRaw(FakeRaw):
    """A RAW file that is developed to a prepared image."""
    def __init__(self, preview, developed, flip=0, exif=None):
        width, height = developed.size[::-1] if flip & 4 else developed.size
        super().__init__(preview, flip=flip, exif=exif, sensor=(width, height))
        self.developed = developed

    def postprocess(self, **options):
        return np.asarray(self.developed)


@pytest.fixture
def prepared(tmp_path, monkeypatch):
    def arrange(*args, **options):
        monkeypatch.setattr(images.rawpy, 'imread', lambda p: PreparedRaw(*args, **options))
        (tmp_path / 'a.nef').touch()
        return tmp_path / 'a.nef'
    return arrange


def alike(a, b):
    """How much two images look the same."""
    small = [np.asarray(i.convert('L').resize((48, 48)), dtype=float).ravel() for i in (a, b)]
    return np.corrcoef(*small)[0, 1]


PART = (0.2, 0.25, 0.5, 0.5)


def test_a_crop_needs_a_larger_preview(prepared):
    """4200 pixels are enough for the whole photo, but not for half of it."""
    photo = scene(4, (6000, 4000))
    path = prepared(photo.resize((4200, 2800)), photo)
    whole, notes = convert(path, WHATSAPP)
    assert notes == [] and max(whole.size) == 4096
    img, notes = convert(path, WHATSAPP, PART)
    assert notes == [NOTE_DEVELOPED] and img.size == (3000, 2000)
    assert alike(img, whole.crop(crops.pixels(PART, *whole.size))) > 0.99
    path = prepared(photo, photo)
    assert convert(path, WHATSAPP, PART)[1] == []


def test_a_crop_of_a_raw_file_that_was_turned(prepared):
    exif = Image.Exif()
    exif[0x0112] = 6
    upright = scene(4, (4000, 6000))
    sideways = upright.resize((1600, 2400)).transpose(Image.Transpose.ROTATE_90)
    path = prepared(sideways, upright, flip=6, exif=exif)
    img, notes = convert(path, WHATSAPP, PART)
    assert notes == [NOTE_DEVELOPED] and img.size == (2000, 3000)
    assert alike(img, upright.crop(crops.pixels(PART, *upright.size))) > 0.99


@pytest.mark.parametrize('flip', [0, 6])
def test_a_preview_of_another_shape(prepared, flip):
    """The developed image shows more, so the part would be somewhere else in it."""
    sensor = scene(4, (6000, 4500))
    preview = sensor.crop((0, 560, 6000, 3940)).resize((2400, 1352))
    if flip:
        sensor, preview = (i.transpose(Image.Transpose.ROTATE_270) for i in (sensor, preview))
    img, notes = convert(prepared(preview, sensor, flip=flip), WHATSAPP, PART)
    assert notes == [export_module.NOTE_ONLY_PREVIEW]
    assert img.size == ((676, 1200) if flip else (1200, 676))
    assert alike(img, preview.crop(crops.pixels(PART, *preview.size))) > 0.99
    assert convert(prepared(preview, sensor, flip=flip), WHATSAPP)[1] == [NOTE_DEVELOPED]


def test_the_crop_of_the_real_raw_sample(prepared):
    """Its preview is larger than its sensor. With a smaller one, it is developed."""
    whole, _ = convert(RAW_SAMPLE, WHATSAPP)
    expected = whole.crop(crops.pixels(PART, *whole.size))
    img, notes = convert(RAW_SAMPLE, WHATSAPP, PART)
    assert notes == [] and img.tobytes() == expected.tobytes()
    path = prepared(whole.resize((900, 900)), whole)
    developed, notes = convert(path, WHATSAPP, PART)
    assert notes == [NOTE_DEVELOPED] and developed.tobytes() == expected.tobytes()
