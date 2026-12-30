"""Finding bodies, with prepared output of the network and with fake models."""

import cv2
import numpy as np
import pytest
from fake_faces import BodyModel, ColourModel, a_face, body_entry, face_photo
from helpers import raw_photo, save, scene
from PIL import Image

from curator import bodies, faces, images, models
from curator.measure import UNREADABLE
from curator.pipeline import Analysis, Settings
from curator.store import open_store
from curator.workers import Stopped

# ------------------------------------------------------------------------ the network


def outputs(*things):
    """What NanoDet returns for things in its input: (kind, confidence, left, top, right,
    bottom), in pixels. Each is in the cell in its middle, of the stride 32."""
    result = []
    for stride in (8, 16, 32):
        cells = 416 // stride
        kinds = np.full((1, cells * cells, 80), 0.01, np.float32)
        sides = np.zeros((1, cells * cells, 32), np.float32)
        for kind, confidence, *box in things if stride == 32 else ():
            column, row = (int((box[i] + box[i + 2]) / 2 // stride) for i in (0, 1))
            cell = row * cells + column
            x, y = column * stride + 15.5, row * stride + 15.5
            kinds[0, cell, kind] = confidence
            for side, distance in enumerate((x - box[0], y - box[1], box[2] - x, box[3] - y)):
                # Between two whole numbers of strides, both are likely.
                whole, part = divmod(distance / stride, 1)
                likely = np.full(8, -50.0)
                likely[int(whole)] = np.log(max(1 - part, 1e-20))
                likely[min(int(whole) + 1, 7)] = np.log(max(part, 1e-20))
                sides[0, cell, side * 8:side * 8 + 8] = likely
        result += [kinds, sides]
    return result


@pytest.mark.parametrize('size, place', [
    ((4000, 3000), (0, 52, 416, 312)), ((3000, 4000), (52, 0, 312, 416)),
    ((3000, 3000), (0, 0, 416, 416))], ids=['horizontal', 'vertical', 'square'])
def test_boxes_are_fractions_of_the_photo(size, place):
    photo = np.full((size[1], size[0], 3), 200, np.uint8)
    blob, found = bodies.network_input(photo)
    assert found == place and blob.shape == (1, 3, 416, 416)
    left, top, width, height = place
    box = (left + 0.25 * width, top + 0.2 * height, left + 0.6 * width, top + 0.7 * height)
    ((*fractions,),) = bodies.people_in(outputs((0, 0.8, *box)), place)
    assert fractions == pytest.approx((0.25, 0.2, 0.35, 0.5), abs=1e-4)


def test_the_input_is_in_the_order_of_the_example():
    photo = np.zeros((416, 416, 3), np.uint8)
    photo[:] = (10, 20, 30)                             # blue, green, red
    blob, _ = bodies.network_input(photo)
    assert blob[0, :, 200, 200] == pytest.approx(
        [(30 - 103.53) / 57.375, (20 - 116.28) / 57.12, (10 - 123.675) / 58.395], abs=1e-5)


def test_only_people_are_returned():
    place, box = (0, 52, 416, 312), (100, 100, 200, 250)
    assert len(bodies.people_in(outputs((0, 0.36, *box)), place)) == 1
    assert bodies.people_in(outputs((0, 0.34, *box)), place) == []          # not certain
    assert bodies.people_in(outputs((16, 0.9, *box)), place) == []          # a dog
    assert bodies.people_in(outputs((0, 0.5, *box), (16, 0.9, *box)), place) == []
    assert bodies.people_in(outputs(), place) == []


def test_someone_who_is_found_twice():
    place = (0, 0, 416, 416)
    those = outputs((0, 0.8, 100, 100, 200, 250), (0, 0.5, 104, 100, 230, 250),
                    (0, 0.6, 250, 100, 350, 250))
    assert len(bodies.people_in(those, place)) == 2


def test_only_what_is_in_the_photo():
    place = (0, 52, 416, 312)
    (box,) = bodies.people_in(outputs((0, 0.8, 300, 200, 430, 400)), place)
    assert box[0] + box[2] == 1 and box[1] + box[3] == 1
    assert bodies.people_in(outputs((0, 0.8, 100, 0, 200, 50)), place) == []


def test_the_file_comes_from_a_fixed_place():
    (file,) = bodies.CURRENT.files
    assert file.url.startswith(models.OPENCV_ZOO) and file.url.endswith('/' + file.name)
    assert len(file.sha256) == 64


# --------------------------------------------------------------------------- measuring

@pytest.fixture
def folder(tmp_path, small_crops):
    for i, who in enumerate((['red'], ['green'], ['red', 'blue'])):
        face_photo(tmp_path / 'photos' / f'{i}.png', *who, seed=i)
    save(tmp_path / 'photos' / 'view.png', scene(9))
    return tmp_path / 'photos'


FAR = a_face('someone', (0.45, 0.3, 0.05, 0.06), 60)


def look(folder, model, watch=lambda *progress: None, found=None):
    """Look for bodies like Finish does. Returns the suggestions and the problems."""
    with open_store() as store:
        analysis, suggested = Analysis(store, folder, Settings()), {}
        found = found or {name: [] if name == 'view.png' else [FAR] for name in analysis.photos}
        analysis.crops(body_entry(model), model, found, suggested, watch)
        return suggested, analysis.problems


def test_only_photos_with_distant_people_are_measured(folder):
    model = BodyModel(boxes=[(0.4, 0.3, 0.12, 0.5)])
    near = a_face('someone', (0.3, 0.3, 0.2, 0.3), 600)
    suggested, problems = look(folder, model, found={
        '0.png': [FAR], '1.png': [near], '2.png': [near, FAR], 'view.png': []})
    assert model.calls == 1 and set(suggested) == {'0.png'} and problems == {}


def test_a_second_run_decodes_nothing(folder, monkeypatch):
    model = BodyModel(boxes=[(0.4, 0.3, 0.12, 0.5)])
    first = look(folder, model)
    assert model.calls == 3 and set(first[0]) == {'0.png', '1.png', '2.png'}
    monkeypatch.setattr(images, 'imread_bgr', None)
    assert look(folder, model) == first and model.calls == 3


def test_a_stopped_run_continues(folder, one_at_a_time):
    def stop(done, total, photo):
        assert total == 3
        if done == 2:
            raise Stopped
    model = BodyModel()
    with pytest.raises(Stopped):
        look(folder, model, stop)
    assert model.calls == 2
    look(folder, model)
    assert model.calls == 3


def test_a_photo_that_cannot_be_read(folder, one_at_a_time):
    (folder / '0.png').write_bytes(b'damaged')
    model = BodyModel(boxes=[(0.4, 0.3, 0.12, 0.5)])
    suggested, problems = look(folder, model)
    assert set(suggested) == {'1.png', '2.png'} and problems == {'0.png': UNREADABLE}


def measured(path, model):
    values, complete = bodies.measuring(model)(path)
    assert complete
    return values


@pytest.mark.parametrize('ext', ['jpg', 'png', 'tif', 'heic', 'webp'])
@pytest.mark.parametrize('orientation', [1, 3, 6])
def test_the_size_is_of_the_upright_photo(tmp_path, ext, orientation):
    exif = Image.Exif()
    exif[0x0112] = orientation
    path = save(tmp_path / f'a.{ext}', scene(1, (320, 200)), exif=exif)
    values = measured(path, lambda bgr: [(0.1, 0.2, 0.3, 0.4)])
    if ext == 'webp' and orientation != 1:              # OpenCV doesn't turn it
        assert values['boxes'] == []
    else:
        assert values == {'size': [200, 320] if orientation == 6 else [320, 200],
                          'boxes': [[0.1, 0.2, 0.3, 0.4]]}


def test_photos_that_say_in_other_ways_how_to_turn_them(tmp_path):
    """OpenCV ignores both of these, and Pillow doesn't. A name can be wrong."""
    xmp = (b'<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/'
           b'22-rdf-syntax-ns#"><rdf:Description xmlns:tiff="http://ns.adobe.com/tiff/1.0/" '
           b'tiff:Orientation="6"/></rdf:RDF></x:xmpmeta>')
    scene(1, (320, 200)).save(tmp_path / 'xmp.jpg', xmp=xmp)
    exif = Image.Exif()
    exif[0x0112] = 6
    save(tmp_path / 'a.webp', scene(1, (320, 200)), exif=exif).rename(tmp_path / 'webp.jpg')
    save(tmp_path / 'a.jpg', scene(1, (320, 200)), exif=exif).rename(tmp_path / 'jpg.webp')
    find = [(0.1, 0.2, 0.3, 0.4)]
    assert measured(tmp_path / 'xmp.jpg', lambda bgr: find)['boxes'] == []
    assert measured(tmp_path / 'webp.jpg', lambda bgr: find)['boxes'] == []
    assert len(measured(tmp_path / 'jpg.webp', lambda bgr: find)['boxes']) == 1


class SidewaysRaw:
    """A RAW file whose preview doesn't say how it has to be turned."""
    def __init__(self, flip, size):
        self.sizes = type('Sizes', (), {'width': 600, 'height': 400, 'flip': flip})
        self.size = size

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


@pytest.mark.parametrize('flip, size, upright', [
    (0, (600, 400), True), (3, (600, 400), False), (6, (600, 400), False),
    (6, (400, 600), True)])
def test_raw_previews_that_do_not_say_how_to_turn_them(tmp_path, monkeypatch, flip, size,
                                                       upright):
    jpeg = save(tmp_path / 'preview.jpg', scene(1, size)).read_bytes()
    monkeypatch.setattr(images, '_embedded_jpeg', lambda path: jpeg)
    monkeypatch.setattr(images.rawpy, 'imread', lambda path: SidewaysRaw(flip, size))
    assert images.is_read_upright(tmp_path / 'a.nef') == upright


def test_a_real_raw_file(tmp_path):
    values = measured(raw_photo(tmp_path / 'a.rw2'), lambda bgr: [(0.1, 0.2, 0.3, 0.4)])
    assert values == {'size': [1920, 1920], 'boxes': [[0.1, 0.2, 0.3, 0.4]]}


def test_a_model_that_fails_for_one_photo(folder, one_at_a_time):
    def fail(bgr):
        raise cv2.error('an odd photo')
    assert look(folder, fail) == ({}, dict.fromkeys(['0.png', '1.png', '2.png'], UNREADABLE))


def test_faces_and_bodies_do_not_share_their_data(folder):
    look(folder, BodyModel())
    with open_store() as store:
        analysis, found = Analysis(store, folder, Settings()), {}
        analysis.people(faces.CURRENT, ColourModel(), found, lambda *progress: None)
        assert store.delete_measurements(bodies.STEP_PREFIX) == 3
        assert store.delete_measurements(faces.STEP_PREFIX) == 4
