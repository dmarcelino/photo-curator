"""How light the faces in a photo are, compared with the rest of it."""

import io
import json
import logging

import cv2
import numpy as np
import pytest
from fake_faces import ColourModel, a_face, dark_photo, face_photo, finder_entry
from helpers import save
from PIL import Image, ImageCms, ImageDraw
from test_convert import display_p3_profile

from curator import brighter, faces, images
from curator.pipeline import Analysis, Settings
from curator.store import open_store
from curator.workers import Stopped


def grey(lightness):
    """The value from 0 to 255 of a grey with this lightness, by the definition of CIE L*."""
    y = ((lightness + 16) / 116) ** 3 if lightness > 8 else lightness * 27 / 24389
    return round(255 * (12.92 * y if y <= 0.0031308 else 1.055 * y ** (1 / 2.4) - 0.055))


def measured(path, *those):
    values, _ = faces.measuring_lightness(list(those))(path)
    return values


# ---------------------------------------------------------------------------- one photo

BOX = (0.25, 0.25, 0.25, 0.5)                    # x, y, width and height


def portrait(size=(800, 400), face=17, rest=46):
    width, height = size
    img = Image.new('RGB', size, (grey(rest),) * 3)
    ImageDraw.Draw(img).rectangle(
        (width * .25, height * .25, width * .5, height * .75), fill=(grey(face),) * 3)
    return img


@pytest.mark.parametrize('face, rest', [(17, 46), (55, 85), (0, 100), (30, 30)])
def test_known_values(tmp_path, face, rest):
    values = measured(save(tmp_path / 'a.png', portrait(face=face, rest=rest)),
                      a_face('someone', BOX))
    assert values['faces'] == [pytest.approx(face, abs=0.25)]
    assert values['rest'] == pytest.approx(rest, abs=0.25)


def test_hair_and_clothes_do_not_count(tmp_path):
    """Neither for the face nor for the rest: only what is well inside, and well outside."""
    img = portrait()
    draw = ImageDraw.Draw(img)
    draw.rectangle((200, 100, 400, 130), fill='white')           # the upper edge of the box
    draw.rectangle((165, 45, 435, 99), fill='white')             # just around it
    values = measured(save(tmp_path / 'a.png', img), a_face('someone', BOX))
    without = measured(save(tmp_path / 'b.png', portrait()), a_face('someone', BOX))
    assert (values['faces'], values['rest']) == (without['faces'], without['rest'])


def test_several_faces_in_their_order(tmp_path):
    img = portrait()
    ImageDraw.Draw(img).rectangle((600, 100, 700, 300), fill=(grey(70),) * 3)
    those = a_face('b', (0.75, 0.25, 0.125, 0.5)), a_face('a', BOX)
    values = measured(save(tmp_path / 'a.png', img), *those)
    assert values['faces'] == [pytest.approx(70, abs=0.3), pytest.approx(17, abs=0.3)]
    assert values['rest'] == pytest.approx(46, abs=0.3)


@pytest.mark.parametrize('box', [(-0.1, -0.2, 0.4, 0.5), (0.9, 0.9, 0.3, 0.3), (0, 0, 1, 1),
                                 (0.5, 0.5, 0.0001, 0.0001)])
def test_faces_at_the_edge_and_very_large_or_small_ones(tmp_path, box):
    path = save(tmp_path / 'a.png', Image.new('RGB', (300, 200), (grey(40),) * 3))
    values = measured(path, a_face('someone', box))
    assert values['faces'] == [pytest.approx(40, abs=0.3)]
    assert values['rest'] == (None if box == (0, 0, 1, 1) else pytest.approx(40, abs=0.3))


def test_a_wide_colour_space(tmp_path):
    """The colours count, not the numbers in the file."""
    img = portrait()
    draw = ImageDraw.Draw(img)
    draw.rectangle((200, 100, 400, 300), fill=(0, 90, 0))
    img.save(tmp_path / 'srgb.png')
    img.save(tmp_path / 'p3.png', icc_profile=display_p3_profile())
    p3 = ImageCms.ImageCmsProfile(io.BytesIO(display_p3_profile()))
    lab = ImageCms.profileToProfile(Image.new('RGB', (1, 1), (0, 90, 0)), p3,
                                    ImageCms.createProfile('LAB'), outputMode='LAB')
    expected = lab.getpixel((0, 0))[0] / 2.55
    (srgb,), (wide,) = (measured(tmp_path / name, a_face('someone', BOX))['faces']
                        for name in ('srgb.png', 'p3.png'))
    # LittleCMS compares with the white of paper, and sRGB can't show this green.
    assert wide == pytest.approx(expected, abs=1.5) and wide != srgb


@pytest.mark.parametrize('orientation', range(1, 9))
def test_rotated_photos(tmp_path, orientation):
    """Faces are found in the upright photo, so it is measured there, too."""
    undo = {1: None, 2: Image.Transpose.FLIP_LEFT_RIGHT, 3: Image.Transpose.ROTATE_180,
            4: Image.Transpose.FLIP_TOP_BOTTOM, 5: Image.Transpose.TRANSPOSE,
            6: Image.Transpose.ROTATE_90, 7: Image.Transpose.TRANSVERSE,
            8: Image.Transpose.ROTATE_270}[orientation]
    exif = Image.Exif()
    exif[0x0112] = orientation
    upright = portrait()
    path = save(tmp_path / 'a.jpg', upright if undo is None else upright.transpose(undo), exif=exif)
    values = measured(path, a_face('someone', BOX))
    assert values['faces'] == [pytest.approx(17, abs=0.5)]
    assert values['rest'] == pytest.approx(46, abs=0.5)


def test_a_photo_that_is_not_read_upright(tmp_path, monkeypatch):
    path = save(tmp_path / 'a.png', portrait())
    monkeypatch.setattr(images, 'is_read_upright', lambda path: False)
    values = measured(path, a_face('someone', BOX))
    assert values == {'faces': [], 'rest': None}
    assert brighter.suggestion([a_face('someone', BOX)], values, 40) is None


def test_the_size_hardly_matters(tmp_path):
    large = measured(save(tmp_path / 'a.png', portrait((4000, 2000))), a_face('someone', BOX))
    small = measured(save(tmp_path / 'b.png', portrait((400, 200))), a_face('someone', BOX))
    assert large['faces'] == pytest.approx(small['faces'], abs=0.1)
    assert large['rest'] == pytest.approx(small['rest'], abs=0.1)


def test_the_real_calculation_agrees_with_the_definition():
    ramp = np.arange(256, dtype=np.float32)[None, :, None].repeat(3, 2) / 255
    values = cv2.cvtColor(ramp, cv2.COLOR_RGB2LAB)[0, :, 0]
    assert [grey(v) for v in values] == list(range(256))


# ----------------------------------------------------------------------------- a folder

@pytest.fixture
def folder(tmp_path):
    """Two photos with dark faces, one with a light face, and one with nobody."""
    folder = tmp_path / 'photos'
    dark_photo(folder / 'dark1.png', 'shadow', seed=1)
    dark_photo(folder / 'dark2.png', 'dusk', 'shadow', seed=2)
    dark_photo(folder / 'light.png', 'yellow', seed=3)
    face_photo(folder / 'nobody.png', seed=4)
    return folder


def look(folder, model=None, watch=lambda *progress: None, **changes):
    """The suggestions, as {name: its Brighter}, and the problems."""
    found, suggested, entry = {}, {}, finder_entry(model, **changes)
    with open_store() as store, pytest.MonkeyPatch.context() as patch:
        patch.setattr(faces, 'FINDER', entry)
        analysis = Analysis(store, folder, Settings())
        analysis.where_faces_are(entry, entry.load({}), found, lambda *progress: None)
        try:
            analysis.brighter(found, suggested, watch)
        except Stopped:
            pass
    return suggested, analysis.problems


@pytest.fixture
def measured_photos(monkeypatch):
    """The names of the photos in which the lightness was measured."""
    names, read = [], faces.upright_in_srgb
    monkeypatch.setattr(faces, 'upright_in_srgb',
                        lambda path, *how: names.append(path.name) or read(path, *how))
    return names


def test_a_second_run_decodes_nothing(folder, measured_photos, monkeypatch):
    first, problems = look(folder)
    assert set(first) == {'dark1.png', 'dark2.png'} and problems == {}
    assert sorted(measured_photos) == ['dark1.png', 'dark2.png', 'light.png']      # not nobody
    monkeypatch.setattr(images, 'imread_bgr', None)
    monkeypatch.setattr(faces, 'upright_in_srgb', None)
    assert look(folder) == (first, {})


def test_only_a_changed_photo_is_measured_again(folder, measured_photos):
    look(folder), measured_photos.clear()
    dark_photo(folder / 'light.png', 'shadow', seed=3)
    assert set(look(folder)[0]) == {'dark1.png', 'dark2.png', 'light.png'}
    assert measured_photos == ['light.png']


def test_another_version_measures_again(folder, measured_photos, monkeypatch):
    look(folder), measured_photos.clear()
    monkeypatch.setattr(faces, '_LIGHTNESS_VERSION', 2)
    look(folder)
    assert len(measured_photos) == 3


def test_faces_that_are_too_small_are_not_measured(folder, measured_photos):
    assert look(folder, smallest=61) == ({}, {}) and measured_photos == []


def test_a_stopped_run_continues(folder, measured_photos, one_at_a_time):
    def stop(done, total, photo):
        if done == 1:
            raise Stopped
    look(folder, watch=stop)
    assert len(measured_photos) < 3
    assert set(look(folder)[0]) == {'dark1.png', 'dark2.png'}
    assert sorted(measured_photos) == ['dark1.png', 'dark2.png', 'light.png']


def test_a_photo_that_cannot_be_read_does_not_stop_the_others(folder, monkeypatch, caplog):
    read = faces.upright_in_srgb

    def fails(path, *how):
        if path.name == 'dark1.png':
            raise OSError('the disk was removed')
        return read(path, *how)
    monkeypatch.setattr(faces, 'upright_in_srgb', fails)
    with caplog.at_level(logging.WARNING):
        suggested, problems = look(folder)
    assert set(suggested) == {'dark2.png'} and set(problems) == {'dark1.png'}
    monkeypatch.setattr(faces, 'upright_in_srgb', read)
    assert set(look(folder)[0]) == {'dark1.png', 'dark2.png'}          # it is tried again


def test_it_is_saved_as_face_data(folder):
    look(folder)
    with open_store() as store:
        rows = store._query("SELECT step, version, \"values\" FROM measurement "
                            "WHERE step LIKE '%lightness'")
        assert len(rows) == 3
        for step, version, result in rows:
            assert step == 'faces:found:colours:lightness' and version == 1001
            assert set(json.loads(result)) == {'faces', 'rest'}
        assert store.delete_measurements(faces.STEP_PREFIX)
        assert store._query('SELECT * FROM measurement') == []


def test_what_is_saved_about_lightness_keeps_its_name():
    assert faces.FINDER.lightness_step == 'faces:found:yunet-2026may:lightness'
    assert faces.FINDER.lightness_version == 1001
    assert faces.FINDER.lightness_step.startswith(faces.FOUND_PREFIX)


def test_the_model_finds_the_faces_of_the_tests(folder):
    """Or the tests above would say nothing."""
    for name, count in (('dark1.png', 1), ('dark2.png', 2), ('light.png', 1), ('nobody.png', 0)):
        assert len(ColourModel()(cv2.imread(str(folder / name)))) == count
