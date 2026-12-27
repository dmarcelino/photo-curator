"""Reading photos: every format, rotation, sharpness and camera details."""

import io
import os

import cv2
import numpy as np
import pytest
from helpers import RAW_SAMPLE, blurred, raw_photo, save, scene
from PIL import Image, ImageDraw
from PIL.TiffImagePlugin import IFDRational

import raw_loader

FORMATS = ('jpg', 'jpeg', 'png', 'tif', 'tiff', 'bmp', 'webp', 'heic', 'heif', 'hif')
ORANGE = (230, 120, 20)


def is_orange(rgb):
    return np.abs(np.asarray(rgb, dtype=int) - ORANGE).max() < 12


def served(client, app, path, route='/api/image'):
    app.state['folder'] = str(path.parent)
    response = client.get(route, query_string={'path': str(path)})
    assert response.status_code == 200
    return response


# ------------------------------------------------------------------- decoding

@pytest.mark.parametrize('ext', FORMATS)
def test_every_format_decodes_with_the_right_colours(tmp_path, ext):
    path = save(tmp_path / f'photo.{ext}', Image.new('RGB', (400, 300), ORANGE))
    assert is_orange(raw_loader.open_image_pil(path).convert('RGB').getpixel((200, 150)))
    bgr = raw_loader.imread_bgr(str(path))
    assert is_orange(bgr[bgr.shape[0] // 2, bgr.shape[1] // 2][::-1])
    assert raw_loader.imread_gray(str(path)).shape == bgr.shape[:2]


@pytest.mark.parametrize('ext', ('jpg', 'heic', 'rw2'))
def test_accented_folder_and_file_names(tmp_path, cull, dedup, rank, ext):
    """OpenCV's own file reading can't open these on Windows."""
    path = tmp_path / 'Férias São João 写真' / f'avó.{ext}'
    raw_photo(path) if ext == 'rw2' else save(path, scene(1))
    assert list(cull(path.parent)) == [path.name]
    assert dedup(path.parent) == rank(path.parent) == [path.name]


def test_raw_uses_the_embedded_preview():
    img = raw_loader.open_image_pil(RAW_SAMPLE)
    assert (img.format, img.size) == ('JPEG', (1920, 1920))
    assert raw_loader.imread_bgr(RAW_SAMPLE).shape == (960, 960, 3)


def test_raw_without_a_preview_is_developed(monkeypatch):
    preview = np.asarray(raw_loader.open_image_pil(RAW_SAMPLE).convert('RGB').resize((32, 32)))
    monkeypatch.setattr(raw_loader, '_embedded_jpeg', lambda path: None)
    img = raw_loader.open_image_pil(RAW_SAMPLE)
    assert img.width == img.height > 500
    assert raw_loader.imread_bgr(RAW_SAMPLE).shape == (img.height, img.width, 3)
    # The same picture as the preview, not just any pixels.
    developed = np.asarray(img.resize((32, 32)))
    assert np.corrcoef(preview.ravel(), developed.ravel())[0, 1] > 0.8


@pytest.mark.parametrize('ext', ('jpg', 'png', 'heic', 'cr2'))
def test_unreadable_files_do_not_raise(tmp_path, app, ext):
    path = tmp_path / f'broken.{ext}'
    path.write_bytes(b'not a photo')
    assert raw_loader.imread_bgr(str(path)) is None
    assert raw_loader.imread_gray(str(path)) is None
    assert app.make_thumb_file(str(path)) is None
    assert app.extract_exif(str(path)) == {}
    with pytest.raises(OSError):
        raw_loader.open_image_pil(path)


def test_empty_and_missing_files_do_not_raise(tmp_path):
    (tmp_path / 'empty.jpg').touch()
    for name in ('empty.jpg', 'missing.jpg'):
        assert raw_loader.imread_bgr(str(tmp_path / name)) is None
        assert raw_loader.imread_gray(str(tmp_path / name)) is None


# ------------------------------------------------------------------ the browser

def test_the_browser_gets_the_original_jpeg(tmp_path, client, app):
    path = save(tmp_path / 'a.jpg', scene(1))
    assert served(client, app, path).data == path.read_bytes()


@pytest.mark.parametrize('ext', ('heic', 'rw2'))
def test_the_browser_gets_heic_and_raw_as_jpeg(tmp_path, client, app, ext):
    path = tmp_path / f'a.{ext}'
    raw_photo(path) if ext == 'rw2' else save(path, scene(1))
    original = path.read_bytes()
    img = Image.open(io.BytesIO(served(client, app, path).data))
    assert (img.format, img.size) == ('JPEG', (1920, 1920) if ext == 'rw2' else (800, 600))
    assert path.read_bytes() == original


def test_rotation_is_applied_everywhere(tmp_path, client, app):
    """Stored lying on its side, with EXIF asking for a quarter turn."""
    img = Image.new('RGB', (800, 400), 'black')
    ImageDraw.Draw(img).rectangle((0, 0, 200, 400), fill=ORANGE)   # left -> top
    exif = Image.Exif()
    exif[0x0112] = 6
    path = save(tmp_path / 'a.jpg', img, exif=exif)

    thumb = Image.open(io.BytesIO(served(client, app, path, '/api/thumb').data))
    assert thumb.size == (150, 300)
    assert is_orange(thumb.getpixel((75, 20))) and not is_orange(thumb.getpixel((75, 280)))
    bgr = raw_loader.imread_bgr(str(path))
    assert bgr.shape[:2] == (400, 200) and is_orange(bgr[20, 100][::-1])
    wallpaper = app.crop_to_phone(Image.open(path))
    assert is_orange(wallpaper.getpixel((645, 100)))


def test_a_changed_photo_gets_a_new_thumbnail(tmp_path, app):
    path = save(tmp_path / 'a.jpg', scene(1))
    first = app.make_thumb_file(str(path))
    assert app.make_thumb_file(str(path)) == first
    os.utime(path, (1, 1))
    assert app.make_thumb_file(str(path)) != first


@pytest.mark.parametrize('size', [(4000, 3000), (3000, 4000), (1000, 4000), (500, 500)])
def test_wallpaper_is_a_centred_crop(app, size):
    img = Image.new('RGB', size, 'black')
    w, h = size
    ImageDraw.Draw(img).rectangle((w * .45, h * .45, w * .55, h * .55), fill=ORANGE)
    wallpaper = app.crop_to_phone(img)
    assert wallpaper.size == (1290, 2796)
    assert is_orange(wallpaper.getpixel((645, 1398)))
    mask = np.abs(np.asarray(wallpaper, dtype=int) - ORANGE).max(axis=2) < 60
    ys, xs = np.nonzero(mask)
    assert abs(xs.mean() - 645) < 6 and abs(ys.mean() - 1398) < 6
    # Not stretched: the marker keeps its proportions.
    assert (np.ptp(xs) / np.ptp(ys)) == pytest.approx(w / h, rel=0.05)


# ------------------------------------------------------------------- sharpness

def gray(img):
    return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2GRAY)


@pytest.mark.parametrize('seed', range(4))
def test_more_blur_scores_lower(app, seed):
    """Up to a point: once all detail is gone, the score stays near a low floor."""
    for measure in (app.sharpness_score, app.region_sharpness):
        sharp, slight, more, most = [
            measure(gray(blurred(scene(seed), radius))) for radius in (0, 0.5, 1, 1.5)]
        assert sharp > slight > more > most
        for radius in (3, 5, 9):
            assert measure(gray(blurred(scene(seed), radius))) < sharp / 5


@pytest.mark.parametrize('seed', range(4))
def test_haze_is_not_blur(app, seed):
    photo = scene(seed)
    hazy = Image.blend(photo, Image.new('RGB', photo.size, (200, 200, 200)), 0.6)
    assert app.region_sharpness(gray(hazy)) == pytest.approx(app.region_sharpness(gray(photo)), rel=0.15)


def test_a_sharp_subject_on_a_soft_background_is_sharp(tmp_path, cull):
    for seed in range(3):
        save(tmp_path / f'{seed}.jpg', scene(seed))
    subject = blurred(scene(5), 12)
    subject.paste(scene(6).crop((0, 0, 320, 300)), (240, 150))
    save(tmp_path / 'portrait.jpg', subject)
    save(tmp_path / 'missed.jpg', blurred(scene(5), 12))
    tiers = cull(tmp_path)
    assert (tiers['portrait.jpg'], tiers['missed.jpg']) == ('sharp', 'blurry')


@pytest.mark.parametrize('sharpness, quality, rescue, expected', [
    (230, 0, False, ('sharp', False)),
    (229, 0, False, ('soft', False)),
    (90, 0, False, ('soft', False)),
    (89, 0, False, ('blurry', False)),
    (150, 70, True, ('soft', True)),
    (150, 69, True, ('soft', False)),
    (54, 70, True, ('soft', True)),       # a near miss that looks good
    (53, 70, True, ('blurry', False)),
    (54, 70, False, ('blurry', False)),
])
def test_tiers(app, sharpness, quality, rescue, expected):
    assert app.classify_sharpness(sharpness, quality, 90, 230, 70, rescue) == expected


def test_stricter_culling_rejects_more(tmp_path, cull):
    for i in range(6):
        save(tmp_path / f'{i}.jpg', blurred(scene(i), 0.4 + i * 0.5))
    rejected = [list(cull(tmp_path, strictness).values()).count('blurry')
                for strictness in (0.5, 1.0, 2.0, 4.0)]
    assert rejected == sorted(rejected) and rejected[0] < rejected[-1]


# --------------------------------------------------------------- camera details

def test_camera_details(tmp_path, client, app):
    exif = Image.Exif()
    exif[0x010F], exif[0x0110] = 'Canon', 'Canon EOS R5'
    exif.get_ifd(0x8769).update({
        0x829D: IFDRational(28, 10), 0x829A: IFDRational(1, 250),
        0x8827: 400, 0x920A: IFDRational(50, 1)})
    exif.get_ifd(0x8825).update({
        1: 'S', 2: (IFDRational(33), IFDRational(51), IFDRational(30)),
        3: 'E', 4: (IFDRational(151), IFDRational(12), IFDRational(36))})
    path = save(tmp_path / 'a.jpg', scene(1), taken='2024:06:01 12:30:45', exif=exif)
    assert served(client, app, path, '/api/exif').json == {
        'date': '2024-06-01', 'time': '12:30:45', 'camera': 'Canon EOS R5',
        'aperture': 'f/2.8', 'shutter': '1/250s', 'iso': 'ISO 400', 'focal': '50mm',
        'lat': -33.858333, 'lon': 151.21}


def test_camera_details_from_heic_and_raw(tmp_path, app):
    exif = Image.Exif()
    exif[0x010F], exif[0x0110] = 'Apple', 'iPhone 15'
    path = save(tmp_path / 'a.heic', scene(1), taken='2024:06:01 12:30:45', exif=exif)
    assert app.extract_exif(path) == {
        'date': '2024-06-01', 'time': '12:30:45', 'camera': 'Apple iPhone 15'}
    assert app.extract_exif(RAW_SAMPLE)['camera'] == 'Panasonic DMC-LX7'


def test_capture_date_and_lens_come_from_the_camera(tmp_path, app):
    exif = Image.Exif()
    exif[0x0132] = '2024:07:01 09:00:00'       # edited a month later
    exif.get_ifd(0x8769).update({0x9003: '2024:06:01 12:30:45', 0xA434: 'RF50mm F1.8 STM'})
    assert app.extract_exif(save(tmp_path / 'a.jpg', scene(1), exif=exif)) == {
        'date': '2024-06-01', 'time': '12:30:45', 'lens': 'RF50mm F1.8 STM'}


def test_the_modified_date_is_shown_when_there_is_no_other(tmp_path, app):
    exif = Image.Exif()
    exif[0x0132] = '2024:07:01 09:00:00'
    assert app.extract_exif(save(tmp_path / 'a.jpg', scene(1), exif=exif)) == {
        'date': '2024-07-01', 'time': '09:00:00'}


def test_photos_without_camera_details(tmp_path, app):
    assert app.extract_exif(save(tmp_path / 'a.jpg', scene(1))) == {}


@pytest.mark.parametrize('seconds, text', [
    (IFDRational(1, 8000), '1/8000s'), (IFDRational(1, 3), '1/3s'),
    (IFDRational(1), '1.0s'), (IFDRational(25, 10), '2.5s')])
def test_shutter_speed(tmp_path, app, seconds, text):
    exif = Image.Exif()
    exif.get_ifd(0x8769)[0x829A] = seconds
    assert app.extract_exif(save(tmp_path / 'a.jpg', scene(1), exif=exif))['shutter'] == text
