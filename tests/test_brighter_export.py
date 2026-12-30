"""Accepted brighter versions in exports: the same correction for every kind of photo, and
never in an exact copy."""

import io
from pathlib import Path

import numpy as np
import pytest
from helpers import RAW_SAMPLE, save, scene, snapshot
from PIL import Image, ImageFilter
from test_convert import FakeRaw, display_p3_profile, private_photo

from curator import crops, images
from curator import export as export_module
from curator.brighter import Brighter
from curator.export import NOTE_DEVELOPED, PROFILES, convert, export_photos, write_preview
from curator.folders import list_images
from curator.pipeline import to_apply
from curator.store import open_store

WHATSAPP = PROFILES['whatsapp-hd']
HOW = Brighter(1.0, -5.2, -0.6)
BOX = (0.1, 0.3, 0.5, 0.6)


def dark_scene(seed=3, size=(640, 400)):
    """Dark on the left, and light on the right, with details in both."""
    img = np.asarray(scene(seed, size).filter(ImageFilter.GaussianBlur(1)), np.float32)
    ramp = np.linspace(0.12, 1, size[0])[None, :, None]
    return Image.fromarray((img * ramp).astype(np.uint8))


def values(img):
    return np.asarray(img, np.int16)


def difference(a, b):
    """The largest difference between two images, without single pixels that a JPEG changes."""
    small = [i.resize((64, 40), Image.Resampling.BOX) for i in (a, b)]
    return np.abs(values(small[0]) - values(small[1])).max()


def test_dark_parts_are_brighter_and_no_part_is_darker(tmp_path):
    img = np.asarray(dark_scene()).copy()
    img[:, 400:] = 225 + img[:, 400:] // 9                                 # a window
    path = save(tmp_path / 'a.png', Image.fromarray(img))
    plain, bright = (values(convert(path, WHATSAPP, brighter=how)[0]) for how in (None, HOW))
    assert (bright >= plain).all()
    assert bright[:, :160].mean() > 1.25 * plain[:, :160].mean()
    assert abs(bright[:, 440:] - plain[:, 440:]).max() <= 2


@pytest.mark.parametrize('ext', ['jpg', 'png', 'tif'])
@pytest.mark.parametrize('orientation', range(1, 9))
def test_every_orientation(tmp_path, ext, orientation):
    """The same as if the photo had been saved upright."""
    exif = Image.Exif()
    exif[0x0112] = orientation
    path = save(tmp_path / f'a.{ext}', dark_scene(), exif=exif)
    plain, _ = convert(path, WHATSAPP)
    save(tmp_path / 'upright.png', plain)
    assert (plain.height > plain.width) == (orientation >= 5)
    for box in (None, BOX):
        img, notes = convert(path, WHATSAPP, box, HOW)
        expected, _ = convert(tmp_path / 'upright.png', WHATSAPP, box, HOW)
        assert notes == [] and img.tobytes() == expected.tobytes()


@pytest.mark.parametrize('size', [(640, 400), (5000, 3000)], ids=['as it is', 'reduced'])
def test_a_crop_looks_like_that_part_of_the_whole_photo(tmp_path, size):
    path = save(tmp_path / 'a.png', dark_scene(size=size))
    whole, _ = convert(path, WHATSAPP, brighter=HOW)
    part, _ = convert(path, WHATSAPP, BOX, HOW)
    same = whole.crop(crops.pixels(BOX, *whole.size))
    if max(size) <= WHATSAPP.long_edge:
        assert part.tobytes() == same.tobytes()
    else:
        assert max(whole.size) == WHATSAPP.long_edge and difference(part, same) <= 3


def test_a_wide_colour_space(tmp_path):
    """Brightened after the conversion, so it is the same as of the converted photo."""
    dark_scene().save(tmp_path / 'p3.png', icc_profile=display_p3_profile())
    plain, _ = convert(tmp_path / 'p3.png', WHATSAPP)
    assert plain.tobytes() != dark_scene().tobytes()
    save(tmp_path / 'srgb.png', plain)
    for box in (None, BOX):
        img, notes = convert(tmp_path / 'p3.png', WHATSAPP, box, HOW)
        assert notes == []
        assert img.tobytes() == convert(tmp_path / 'srgb.png', WHATSAPP, box, HOW)[0].tobytes()


def test_16_bit_greyscale(tmp_path):
    grey = np.linspace(1500, 60000, 640)[None, :].repeat(400, 0).astype(np.uint16)
    Image.fromarray(grey).save(tmp_path / 'a.png')
    plain, bright = (values(convert(tmp_path / 'a.png', WHATSAPP, brighter=how)[0])
                     for how in (None, HOW))
    assert (bright >= plain).all() and bright[:, 20:80].mean() > 1.2 * plain[:, 20:80].mean()
    assert (bright.max(axis=2) - bright.min(axis=2)).max() == 0             # still grey


@pytest.mark.parametrize('mode', ['RGBA', 'P'])
def test_a_transparent_image(tmp_path, mode):
    """What is transparent becomes white, and stays white."""
    img = dark_scene().convert('RGBA')
    img.paste((0, 0, 0, 0), (0, 0, 640, 100))
    img.convert(mode).save(tmp_path / 'a.png')
    plain, bright = (values(convert(tmp_path / 'a.png', WHATSAPP, brighter=how)[0])
                     for how in (None, HOW))
    assert (bright[:100] == 255).all() and (bright >= plain).all()
    assert bright[200:, :160].mean() > 1.2 * plain[200:, :160].mean()


@pytest.mark.parametrize('preview, box, notes', [
    ((6000, 4000), None, []), ((6000, 4000), BOX, []), ((1600, 1067), None, [NOTE_DEVELOPED]),
    ((1600, 1067), BOX, [NOTE_DEVELOPED])], ids=['large', 'large, a crop', 'small',
                                                 'small, a crop'])
def test_a_raw_file(tmp_path, monkeypatch, preview, box, notes):
    """The preview, and what is developed if that is too small, look the same."""
    photo = dark_scene(size=(6000, 4000))

    class Raw(FakeRaw):
        def postprocess(self, **options):
            return np.asarray(photo)
    monkeypatch.setattr(images.rawpy, 'imread',
                        lambda path: Raw(photo.resize(preview), sensor=photo.size))
    (tmp_path / 'a.nef').touch()
    save(tmp_path / 'a.png', photo)
    img, noted = convert(tmp_path / 'a.nef', WHATSAPP, box, HOW)
    expected, _ = convert(tmp_path / 'a.png', WHATSAPP, box, HOW)
    assert noted == notes and img.size == expected.size and difference(img, expected) <= 4
    assert difference(img, convert(tmp_path / 'a.png', WHATSAPP, box)[0]) > 10


def test_the_real_raw_sample():
    plain, _ = convert(RAW_SAMPLE, WHATSAPP)
    bright, notes = convert(RAW_SAMPLE, WHATSAPP, brighter=HOW)
    assert notes == [] and bright.size == plain.size and (values(bright) >= values(plain)).all()


def test_no_metadata(tmp_path):
    photo = private_photo(tmp_path / 'a.jpg')
    export_module._write_jpeg(photo, tmp_path / 'plain.jpg', WHATSAPP)
    export_module._write_jpeg(photo, tmp_path / 'b.jpg', WHATSAPP, brighter=HOW)
    data = (tmp_path / 'b.jpg').read_bytes()
    assert b'SECRET' not in data and b'Exif' not in data
    assert set(Image.open(io.BytesIO(data)).info) == set(Image.open(tmp_path / 'plain.jpg').info)


@pytest.mark.parametrize('box', [None, BOX])
def test_the_page_shows_what_is_exported(tmp_path, box):
    path = save(tmp_path / 'a.jpg', dark_scene(size=(3000, 1875)))

    def gap(how):
        """Hard edges look a bit different in a smaller size, also without a correction."""
        write_preview(path, tmp_path / 'shown.jpg', box or (0.0, 0.0, 1.0, 1.0), 800, how)
        exported, _ = convert(path, WHATSAPP, box, how)
        return difference(Image.open(tmp_path / 'shown.jpg'), exported)
    assert gap(HOW) <= gap(None) + 3
    assert difference(*(convert(path, WHATSAPP, box, how)[0] for how in (None, HOW))) > 15


# ------------------------------------------------------------------------ a whole export

@pytest.fixture
def folder(tmp_path):
    folder = tmp_path / 'Christmas'
    save(folder / 'a.png', dark_scene(1)), save(folder / 'b.png', dark_scene(2))
    return folder


@pytest.fixture
def output(tmp_path):
    (tmp_path / 'exports').mkdir()
    return tmp_path / 'exports'


def accepted(folder, versions):
    with open_store() as store:
        photos = {p.name: p for p in store.photos(folder, list_images(folder))}
    return to_apply(photos, versions)


def exported(folder, output, profile='whatsapp-hd', on_progress=lambda *progress: None, **how):
    """The files of an export of both photos, and the notes."""
    result = export_photos([folder / 'a.png', folder / 'b.png'], folder, output,
                           PROFILES[profile], on_progress, **how)
    return sorted(Path(result.folder).iterdir()), result.notes


def brightness(path):
    return values(Image.open(path)).mean()


def test_only_accepted_versions_are_applied(folder, output):
    before, how = snapshot(folder), accepted(folder, {'a.png': HOW})
    (plain_a, plain_b), _ = exported(folder, output)
    (a, b), notes = exported(folder, output, brighter=how)
    assert notes == [] and brightness(a) > brightness(plain_a) + 2
    assert b.read_bytes() == plain_b.read_bytes() and snapshot(folder) == before


def test_original_files_are_never_brightened(folder, output):
    how = accepted(folder, {'a.png': HOW})
    (a, b), notes = exported(folder, output, 'originals', brighter=how)
    assert a.read_bytes() == (folder / 'a.png').read_bytes()
    assert notes == [{'name': 'a.png', 'note': export_module.NOTE_NOT_BRIGHTENED}]
    _, notes = exported(folder, output, 'originals', brighter=how,
                        crops=accepted(folder, {'a.png': BOX}))
    assert notes == [{'name': 'a.png', 'note': export_module.NOTE_NOT_CROPPED},
                     {'name': 'a.png', 'note': export_module.NOTE_NOT_BRIGHTENED}]


@pytest.mark.parametrize('when', ['before', 'during'])
def test_a_photo_that_was_changed_since(folder, output, when):
    how = accepted(folder, {'a.png': HOW})

    def edit(*progress):
        save(folder / 'a.png', dark_scene(5))
    if when == 'before':
        edit()
    (a, _), notes = exported(folder, output, on_progress=edit if when == 'during'
                             else lambda *progress: None, brighter=how)
    assert notes == [{'name': 'a.png', 'note': export_module.NOTE_CHANGED_BRIGHTER}]
    plain, _ = convert(folder / 'a.png', WHATSAPP)
    assert abs(brightness(a) - values(plain).mean()) < 0.5


def test_a_choice_that_changes_during_an_export(folder, output):
    how, others = accepted(folder, {'a.png': HOW}), accepted(folder, {'b.png': HOW})
    (plain_a, plain_b), _ = exported(folder, output)

    def change(*progress):
        how.clear(), how.update(others)
    (a, b), _ = exported(folder, output, on_progress=change, brighter=how)
    assert brightness(a) > brightness(plain_a) + 2 and b.read_bytes() == plain_b.read_bytes()
