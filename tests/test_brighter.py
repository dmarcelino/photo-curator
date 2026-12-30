"""Which photos get a brighter version suggested, and what the correction does."""

import cv2
import numpy as np
import pytest
from fake_faces import a_face
from helpers import scene
from PIL import Image

from curator import brighter
from curator.brighter import Brighter, Correction, a_little, suggestion

SMALLEST = 40
LINEAR = brighter._LINEAR


def face(height=0.2, pixels=100):
    return a_face('someone', (0.1, 0.1, height, height), pixels)


def suggested(lightness, rest, faces=None):
    lightness = lightness if isinstance(lightness, list) else [lightness]
    return suggestion(faces or [face() for _ in lightness],
                      {'faces': lightness, 'rest': rest}, SMALLEST)


# ----------------------------------------------------------------------------- the rule

def test_in_front_of_a_window():
    how = suggested(17, 46)
    assert how.stops == 1 and how.dark < how.light
    assert how.dark == pytest.approx(np.log2(((17 + 16) / 116) ** 3) + 0.3)
    assert how.light == pytest.approx(np.log2(((85 + 16) / 116) ** 3))


@pytest.mark.parametrize('lightness, rest', [
    (20, 25),                          # a dark evening photo
    (55, 85),                          # snow
    (28, 40),                          # dark skin in even light
    (30, 80), (30.01, 80),             # exactly 30 is not under 30
    (24, 43.99), (15, 5)])
def test_no_suggestion(lightness, rest):
    assert suggested(lightness, rest) is None


@pytest.mark.parametrize('lightness, rest', [(29.99, 80), (24, 44), (28.3, 48.3), (0, 20)])
def test_just_within_the_limits(lightness, rest):
    assert 0 < suggested(lightness, rest).stops <= 1


def test_a_little_brighter():
    """Half as many stops, and the same parts of the photo."""
    how = suggested(17, 46)
    assert a_little(how) == Brighter(how.stops / 2, how.dark, how.light)
    assert a_little(suggested(10, 60)).stops == 0.5


def test_how_much():
    """More for faces that are much darker than the rest, but never more than one stop."""
    assert suggested(18, 50).stops == 1
    less = suggested(24, 44).stops
    assert less == pytest.approx(np.log2(((30 + 16) / (24 + 16)) ** 3)) and less < 1
    assert less < suggested(24, 47).stops < 1
    for lightness in np.linspace(0, 29.9, 40):
        for darker in np.linspace(20, 70, 20):
            assert 0 < suggested(lightness, lightness + darker).stops <= 1


@pytest.mark.parametrize('lightness, expected', [
    ([20], True), ([20, 30], True), ([20, 42], False), ([20, 50, 50, 50, 50], False),
    ([20, 21, 22, 50, 50], True), ([20, 21, 50, 50, 50], False)])
def test_several_main_faces(lightness, expected):
    assert bool(suggested(lightness, 60)) == expected


def test_faces_that_do_not_count():
    """Those in the background, and those that are too small."""
    faces = [face(0.2), face(0.09), face(0.09), face(0.2, pixels=39)]
    assert suggested([20, 70, 70, 70], 60, faces)
    assert not suggested([70, 20, 20, 20], 95, faces)
    assert suggested([20], 60, [face(pixels=39)]) is None
    assert suggestion([], {'faces': [], 'rest': 60}, SMALLEST) is None


def test_a_photo_without_anything_around_the_faces():
    assert suggested(10, None) is None


# ----------------------------------------------------------------------- the correction

HOW = suggested(17, 46)


def flat(lightness, size=(300, 200)):
    grey = cv2.cvtColor(np.float32([[[lightness, 0, 0]]]), cv2.COLOR_LAB2RGB)[0, 0]
    return Image.new('RGB', size, tuple(round(float(v) * 255) for v in grey))


def window(size=(1200, 800), detail=True, seed=1):
    """A dark room on the left, and a bright window on the right."""
    img = np.asarray(scene(seed, size) if detail else Image.new('RGB', size, (128, 128, 128)))
    img = img.astype(float)
    middle = size[0] // 2
    img[:, :middle] = 20 + img[:, :middle] / 8
    img[:, middle:] = 225 + img[:, middle:] / 9
    return Image.fromarray(img.astype(np.uint8))


def brightened(img, how=HOW, whole=None, **place):
    result = img.copy()
    Correction(how, whole or img).apply(result, **place)
    return result


def lightness(img):
    return cv2.cvtColor(np.asarray(img).astype(np.float32) / 255, cv2.COLOR_RGB2LAB)[..., 0]


def pixels(img):
    return np.asarray(img).astype(int)


@pytest.mark.parametrize('how', [HOW, suggested(24, 44), suggested(0, 60), suggested(29, 60)])
@pytest.mark.parametrize('img', [scene(3), window(), scene(4).convert('L').convert('RGB')],
                         ids=['scene', 'window', 'grey'])
def test_nothing_gets_darker_or_more_than_one_stop_brighter(how, img):
    before, after = np.asarray(img), np.asarray(brightened(img, how))
    assert (after >= before).all() and (after > before).any()
    # Half a level for rounding, which is much for the darkest ones.
    assert (LINEAR[np.maximum(after, 1) - 1] <= LINEAR[before] * 2 ** how.stops + 1e-6).all()


def test_dark_parts_get_the_full_amount():
    for value in (5, 12, 17):
        img = flat(value)
        before, after = LINEAR[img.getpixel((9, 9))[0]], LINEAR[brightened(img).getpixel((9, 9))[0]]
        assert after / before == pytest.approx(2, rel=0.06)


@pytest.mark.parametrize('value', [86, 92, 100])
def test_light_parts_stay_the_same(value):
    img = flat(value)
    assert np.abs(pixels(brightened(img)) - pixels(img)).max() <= 1


def test_the_window_stays_the_same():
    img = window()
    difference = np.abs(lightness(brightened(img)) - lightness(img))
    assert difference[:, 640:].max() < 0.5 and np.median(difference[:, :560]) > 5


def test_the_light_order_stays():
    """What was lighter before is not darker afterwards."""
    after = [brightened(flat(value)).getpixel((5, 5))[0] for value in range(0, 101, 2)]
    assert after == sorted(after)


def test_grey_stays_grey_and_warm_light_warm():
    grey = pixels(brightened(scene(5).convert('L').convert('RGB')))
    assert (grey.max(axis=2) == grey.min(axis=2)).all()
    warm = Image.new('RGB', (200, 200), (70, 45, 25))
    before, after = (LINEAR[list(img.getpixel((9, 9)))] for img in (warm, brightened(warm)))
    ratios = np.divide(after, before)
    assert ratios.min() > 1.5 and ratios.max() / ratios.min() < 1.05


def test_no_seam_between_dark_and_light():
    """On both sides of the edge, everything is as in the middle of its area, or in between:
    there is neither a light nor a dark line along it."""
    img = window(detail=False)
    row = pixels(brightened(img))[400, :, 0]
    dark, light = row[:600], row[600:]
    assert np.ptp(light) <= 2
    assert dark[0] > pixels(img)[400, 0, 0] + 8
    # Towards the edge it can only fade out, and only a little.
    assert (np.diff(dark) <= 0).all() and dark[0] - dark[-1] <= 4


# ------------------------------------------------------------------------- the same result

@pytest.fixture(scope='module')
def large():
    return window((6000, 4000)).resize((6000, 4000))


@pytest.mark.parametrize('width', [1024, 2048])
def test_the_same_in_every_size(large, width):
    size = width, width * 2 // 3
    expected = brightened(large).resize(size, Image.Resampling.BOX)
    result = brightened(large.resize(size, Image.Resampling.BOX))
    difference = np.abs(lightness(result) - lightness(expected))
    assert np.percentile(difference, 99) <= 2 and difference.mean() < 0.3


@pytest.mark.parametrize('box', [(100, 50, 700, 780), (0, 0, 1200, 800), (599, 300, 601, 301),
                                 (1100, 500, 1200, 800), (0, 255, 1200, 513)])
def test_a_part_looks_like_that_part_of_the_whole(box):
    img = window()
    part = brightened(img.crop(box), whole=img, left=box[0], top=box[1])
    assert (pixels(part) == pixels(brightened(img).crop(box))).all()


@pytest.mark.parametrize('size', [(1, 1), (2, 1), (1, 3000), (3000, 1), (5, 4), (9000, 12),
                                  (40, 257), (1025, 1024)])
def test_very_small_and_very_narrow_photos(size):
    img = Image.new('RGB', size, (30, 30, 30))
    result = brightened(img)
    assert result.size == size and result.mode == 'RGB'
    assert pixels(result).min() > 30 and np.ptp(pixels(result)) == 0


@pytest.mark.parametrize('how, expected', [
    (Brighter(1.0, -5.14, -0.6), [41, 82, 134, 174, 226]),
    (Brighter(0.8, -5.0, -0.6), [38, 77, 131, 174, 226])])
def test_an_accepted_version_stays_as_it_is(how, expected):
    """If this fails, accepted versions no longer look like what the user has seen. See the
    comment in brighter.py. The numbers were calculated with the formula on its own."""
    photos = [Image.new('RGB', (300, 200), (value,) * 3) for value in (27, 59, 119, 171, 226)]
    assert [brightened(photo, how).getpixel((9, 9))[0] for photo in photos] == expected
