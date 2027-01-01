"""Finding faces: the adapter for the real models, and what is saved for a photo."""

import dataclasses
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import cv2
import numpy as np
import pytest
from fake_faces import ColourModel, a_face, drawn_face, entry, face_photo, finder_entry
from helpers import blurred, raw_photo, save, scene
from PIL import Image, ImageFilter

from curator import faces, images, models
from curator.measure import CHANGED, UNREADABLE
from curator.paths import default_data_folder
from curator.pipeline import Analysis, Settings, run
from curator.workers import Stopped
from curator.store import open_store


# ------------------------------------------------------------------- the calculations

def row(x, y, width, height, confidence):
    return [x, y, width, height, *range(10), confidence]


def test_overlapping_detections_are_merged():
    large, same = row(100, 100, 50, 60, 0.95), row(103, 98, 52, 57, 0.97)
    neighbour, touching = row(140, 100, 50, 60, 0.92), row(100, 160, 50, 60, 0.91)
    assert faces.merged([large, same, neighbour, touching]) == [same, neighbour, touching]
    assert faces.merged([same, large]) == [same]
    assert faces.merged([]) == []


@pytest.mark.parametrize('box, expected', [
    ((10, 20, 30, 40), (10, 20, 30, 40)),
    ((-10, -5, 30, 40), (0, 0, 20, 35)),
    ((90, 180, 30, 40), (90, 180, 10, 20)),
    ((-40, 10, 30, 40), None),
    ((10, 200, 30, 40), None)], ids=['inside', 'top left', 'bottom right', 'left of it', 'below it'])
def test_a_box_at_the_edge(box, expected):
    assert faces.visible_box(row(*box, 0.9), 100, 200) == expected


def test_faces_are_saved_without_loss():
    face = a_face('someone')
    (again,) = faces.from_saved([faces._to_saved(face)])
    assert (again.vector == face.vector).all()
    assert (again.box, again.landmarks, again.pixels, again.confidence) == (
        face.box, face.landmarks, face.pixels, face.confidence)
    assert faces.from_saved([]) == []


def test_a_face_without_a_description():
    face = dataclasses.replace(a_face('someone'), vector=None)
    values = faces._to_saved(face)
    assert set(values) == {'box', 'landmarks', 'pixels', 'confidence'}
    assert faces.from_saved([values]) == [face]


# ------------------------------------------------------------------- the real models

@pytest.fixture(scope='module')
def real_contents():
    """The files of the current models: those that are part of the app, and the others from
    where the app has them, or from the folder in PHOTOCURATOR_TEST_MODELS."""
    folder = Path(os.environ.get('PHOTOCURATOR_TEST_MODELS') or default_data_folder() / 'models')
    try:
        return {f.name: ((models.INCLUDED if f.included else folder) / f.name).read_bytes()
                for f in faces.CURRENT.files}
    except OSError:
        pytest.skip(f'the models are not installed in {folder}')


@pytest.fixture
def real_model(real_contents):
    models.models_folder().mkdir(parents=True)
    for file in faces.CURRENT.files:
        if not file.included:
            (models.models_folder() / file.name).write_bytes(real_contents[file.name])
    return models.load(faces.CURRENT)


def drawn_photos():
    """Photos (BGR) with no face, faces of several sizes, and one that is cut off."""
    for i in range(6):
        photo = scene(i, (1600 - 150 * i, 1200))
        for n in range(i % 4):
            photo.paste(drawn_face(150 + 60 * i), (20 + 450 * n % 1000, 50 + 100 * n))
        if i == 5:
            photo.paste(drawn_face(400), (-120, 300))
        yield cv2.cvtColor(np.asarray(photo), cv2.COLOR_RGB2BGR)


def test_what_is_saved_about_faces_keeps_its_name():
    """Or the face data and the ignored people of everybody would be lost."""
    assert faces.CURRENT.step == 'faces:yunet-2026may+sface-2021dec'
    assert faces.CURRENT.version == 2 and faces.CURRENT.sharpness_version == 2002
    assert faces.FINDER.step == 'faces:found:yunet-2026may'


def compare_with_the_finder(model):
    finder, count = models.load(faces.FINDER), 0
    for photo in drawn_photos():
        found, described = finder(photo), model(photo)
        assert all(face.vector is None for face in found)
        assert all(face.vector.shape == (128,) for face in described)
        assert [faces._to_saved(face) for face in found] == [
            faces._to_saved(dataclasses.replace(face, vector=None)) for face in described]
        count += len(found)
    assert count >= 6 and faces.FINDER.smallest == faces.CURRENT.smallest


def test_only_finding_faces_finds_the_same(monkeypatch):
    """The finder is part of the app, so this needs nothing that has to be installed."""
    class Recogniser:
        def setInput(self, face):
            pass

        def forward(self):
            return np.ones((1, 128), np.float32)
    monkeypatch.setattr(cv2.dnn, 'readNetFromONNX', lambda content: Recogniser())
    contents = {f.name: models._read_included(f) if f.included else b'' for f in faces.CURRENT.files}
    compare_with_the_finder(faces.CURRENT.load(contents))


def test_only_finding_faces_finds_the_same_as_the_real_models(real_model):
    compare_with_the_finder(real_model)


@pytest.mark.parametrize('size', [(4000, 3000), (3000, 4000), (641, 333), (50, 40), (3000, 20), (1, 1)])
def test_the_real_models_accept_every_size(real_model, size):
    photo = cv2.cvtColor(np.asarray(scene(1, size)), cv2.COLOR_RGB2BGR)
    for face in real_model(photo):
        assert face.vector.shape == (128,) and len(face.landmarks) == 10


def test_the_real_models_find_a_close_up_and_a_smaller_face(real_model):
    photo = Image.new('RGB', (4000, 3000), (120, 150, 170))
    photo.paste(drawn_face(1500), (100, 100))
    photo.paste(drawn_face(200), (3000, 300))
    found = real_model(cv2.cvtColor(np.asarray(photo), cv2.COLOR_RGB2BGR))
    centres = sorted(((f.box[0] + f.box[2] / 2) * 4000, (f.box[1] + f.box[3] / 2) * 3000)
                     for f in found)
    assert centres == [pytest.approx((850, 1037), abs=80), pytest.approx((3100, 425), abs=15)]
    assert sorted(f.pixels for f in found) == [pytest.approx(142, rel=0.2),
                                               pytest.approx(975, rel=0.2)]


def test_the_real_vectors_are_those_of_opencv(real_contents, real_model, tmp_path):
    """OpenCV's own class can't load a model from memory, so ours has to match it."""
    path = tmp_path / 'model.onnx'
    path.write_bytes(real_contents[faces.CURRENT.files[1].name])
    opencv = cv2.FaceRecognizerSF.create(str(path), '')
    photo = cv2.cvtColor(np.asarray(scene(1)), cv2.COLOR_RGB2BGR)
    for turn in range(0, 360, 45):
        angle = np.deg2rad(turn)
        turned = (faces._POSITIONS - 56) @ [[np.cos(angle), -np.sin(angle)],
                                            [np.sin(angle), np.cos(angle)]] * 1.7 + (400, 300)
        found = np.array(row(0, 0, 9, 9, 1), np.float32)
        found[4:14] = turned.ravel()
        expected = opencv.feature(opencv.alignCrop(photo, found)).ravel()
        vector = real_model._vector(photo, turned)
        assert vector.dtype == np.float32 and np.linalg.norm(vector) == pytest.approx(1)
        assert vector @ expected / np.linalg.norm(expected) > 0.999


def test_the_real_models_find_the_same_with_several_threads(real_model):
    photos = []
    for i in range(12):
        photo = scene(i, (1600 - 100 * i, 1200))
        for n in range(i % 4):
            photo.paste(drawn_face(150 + 20 * i), (20 + 450 * n % 1000, 50 + 100 * n))
        photos.append(cv2.cvtColor(np.asarray(photo), cv2.COLOR_RGB2BGR))

    def saved(photo):
        return [faces._to_saved(face) for face in real_model(photo)]
    one_by_one = [saved(photo) for photo in photos]
    assert sum(map(len, one_by_one)) >= 10
    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(saved, photos * 3)) == one_by_one * 3


def test_only_one_thread_is_in_the_model(monkeypatch):
    inside, most = [], []

    class Detector:
        def __init__(self, *_):
            pass

        def setInputSize(self, size):
            inside.append(size)

        def detect(self, photo):
            time.sleep(0.005)
            most.append(len(inside))
            inside.pop()
            return None, None
    monkeypatch.setattr(cv2.FaceDetectorYN, 'create', Detector)
    monkeypatch.setattr(cv2.dnn, 'readNetFromONNX', lambda content: None)
    model = faces.YUNET_SFACE.load({f.name: b'model' for f in faces.YUNET_SFACE.files})
    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(model, [np.zeros((30, 40, 3), np.uint8)] * 24)) == [[]] * 24
    assert most == [1] * 24
    most.clear()
    model = faces.YUNET.load({f.name: b'model' for f in faces.YUNET.files})
    with ThreadPoolExecutor(8) as pool:
        assert list(pool.map(model, [np.zeros((30, 40, 3), np.uint8)] * 24)) == [[]] * 24
    assert most == [1] * 24


# --------------------------------------------------------------- measuring a folder

@pytest.fixture
def folder(tmp_path):
    folder = tmp_path / 'photos'
    face_photo(folder / 'both.png', 'red', 'blue')
    face_photo(folder / 'nobody.png')
    face_photo(folder / 'red.png', 'red', seed=2)
    return folder


def find(folder, model, watch=lambda *progress: None, **changes):
    """{name: number of faces}, and the problems."""
    found = {}
    with open_store() as store:
        analysis = Analysis(store, folder, Settings())
        try:
            analysis.people(entry(**changes), model, found, watch)
        except Stopped:
            pass
    return {name: len(those) for name, those in found.items()}, analysis.problems


EXPECTED = {'both.png': 2, 'nobody.png': 0, 'red.png': 1}


def test_a_second_run_decodes_nothing(folder, monkeypatch):
    model = ColourModel()
    assert find(folder, model) == (EXPECTED, {}) and model.calls == 3
    monkeypatch.setattr(images, 'imread_bgr', None)
    assert find(folder, model) == (EXPECTED, {}) and model.calls == 3


def test_only_a_changed_photo_is_measured_again(folder):
    model = ColourModel()
    find(folder, model)
    face_photo(folder / 'nobody.png', 'green')
    assert find(folder, model)[0] == dict(EXPECTED, **{'nobody.png': 1}) and model.calls == 4


def test_models_keep_their_own_data(folder):
    first, second = ColourModel(), ColourModel()
    find(folder, first)
    assert find(folder, second, id='other')[0] == EXPECTED and second.calls == 3
    assert find(folder, first)[0] == EXPECTED and first.calls == 3
    find(folder, first, version=2)
    assert first.calls == 6


def test_the_full_size_photo_is_used(folder):
    sizes = []
    find(folder, lambda bgr: sizes.append(bgr.shape) or [])
    assert sizes == [(300, 400, 3)] * 3


def test_blurry_similar_and_unreadable_photos(folder):
    save(folder / 'blurry.png', blurred(scene(3)))
    face_photo(folder / 'red again.png', 'red', seed=2)
    raw_photo(folder / 'camera.rw2')
    (folder / 'broken.jpg').write_bytes(b'not a photo')
    with open_store() as store:
        tiers = run(store, folder, Settings(), lambda *progress: None).tiers
    assert tiers['blurry.png'] == 'blurry'
    model = ColourModel()
    found, problems = find(folder, model)
    assert set(found) == {p.name for p in folder.iterdir()} - {'broken.jpg'}
    assert found['red again.png'] == 1 and problems == {'broken.jpg': UNREADABLE}
    calls = model.calls
    assert find(folder, model)[1] == problems and model.calls == calls


def test_a_stopped_run_continues(folder, one_at_a_time):
    def stop(done, total, photo):
        if done == 2:
            raise Stopped
    model = ColourModel()
    assert find(folder, model, stop)[0] == {'both.png': 2, 'nobody.png': 0} and model.calls == 2
    assert find(folder, model)[0] == EXPECTED and model.calls == 3


def test_a_photo_that_changes_meanwhile(folder, one_at_a_time):
    def change(bgr):
        face_photo(folder / 'red.png', 'green', 'blue')
        return []
    found, problems = find(folder, change)
    assert problems == {'red.png': CHANGED} and 'red.png' not in found


def test_a_model_that_fails_for_one_photo(folder, one_at_a_time):
    colours = ColourModel()

    def fail_once(bgr):
        if not colours.calls:
            colours.calls = 1
            raise cv2.error('an odd photo')
        return colours(bgr)
    found, problems = find(folder, fail_once)
    assert set(found) == {'nobody.png', 'red.png'} and problems == {'both.png': UNREADABLE}


# --------------------------------------------------- where faces are, to look for crops

def find_places(folder, model, watch=lambda *progress: None, **changes):
    """{name: number of faces} of a search that doesn't describe them."""
    found = {}
    with open_store() as store:
        analysis = Analysis(store, folder, Settings())
        try:
            analysis.where_faces_are(finder_entry(model, **changes),
                                     finder_entry(model).load({}), found, watch)
        except Stopped:
            pass
    assert all(face.pixels and face.box for those in found.values() for face in those)
    return {name: len(those) for name, those in found.items()}


@pytest.fixture
def current(monkeypatch):
    monkeypatch.setattr(faces, 'CURRENT', entry())


def saved_steps():
    with open_store() as store:
        return dict(store._query('SELECT step, count(*) FROM measurement GROUP BY step'))


def test_faces_that_people_found_are_used(folder, current, monkeypatch):
    find(folder, ColourModel())
    monkeypatch.setattr(images, 'imread_bgr', None)
    model = ColourModel()
    assert find_places(folder, model) == EXPECTED and model.calls == 0
    assert saved_steps() == {'faces:colours': 3}


def test_only_faces_of_the_current_version_are_used(folder, current):
    find(folder, ColourModel(), version=2)
    model = ColourModel()
    assert find_places(folder, model) == EXPECTED and model.calls == 3


def test_a_second_search_decodes_nothing_and_saves_no_description(folder, current, monkeypatch):
    model = ColourModel()
    assert find_places(folder, model) == EXPECTED and model.calls == 3
    with open_store() as store:
        saved = store._query('SELECT step, "values" FROM measurement')
    assert {step for step, _ in saved} == {'faces:found:colours'} and len(saved) == 3
    assert not any('vector' in values for _, values in saved)
    monkeypatch.setattr(images, 'imread_bgr', None)
    assert find_places(folder, model) == EXPECTED and model.calls == 3


def test_a_stopped_search_continues_after_people(folder, current, one_at_a_time):
    """One photo each from People, from the search that was stopped, and from the next."""
    def stop_after(count):
        def watch(done, total, photo):
            if done == count:
                raise Stopped
        return watch
    find(folder, ColourModel(), stop_after(1))
    model = ColourModel()
    find_places(folder, model, stop_after(2))
    assert model.calls == 1
    assert find_places(folder, model) == EXPECTED and model.calls == 2
    assert saved_steps() == {'faces:colours': 1, 'faces:found:colours': 2}


def test_people_after_a_search_for_crops_describes_the_faces(folder, current):
    find_places(folder, ColourModel())
    model, found = ColourModel(), {}
    with open_store() as store:
        Analysis(store, folder, Settings()).people(entry(), model, found, lambda *progress: None)
    assert model.calls == 3 and all(f.vector is not None for those in found.values() for f in those)


# --------------------------------------------------------------- how sharp a face is

FACE = (0.16, 0.15, 0.68, 0.7)               # where the face is in drawn_face()


def drawn_sharpness(pixels, blur=0):
    """Of a drawn face of this size. `blur` is in % of its width."""
    img = drawn_face(round(pixels / FACE[2]))
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(pixels * blur / 100))
    return faces.sharpness(np.asarray(img.convert('L')), a_face('someone', FACE, pixels))


@pytest.mark.parametrize('pixels', [40, 64, 100, 250, 800])
def test_sharp_and_blurred_faces_are_on_different_sides(pixels):
    assert drawn_sharpness(pixels) > 1.1 * faces.SHARP_ENOUGH
    assert drawn_sharpness(pixels, 5) < faces.SHARP_ENOUGH / 1.3


def test_the_same_face_at_two_sizes_is_about_as_sharp():
    for blur in (0, 2, 5):
        near, distant = drawn_sharpness(800, blur), drawn_sharpness(100, blur)
        assert near == pytest.approx(distant, rel=0.25)


@pytest.mark.parametrize('pixels', [250, 800])
def test_noise_does_not_make_a_blurred_face_sharp(pixels):
    """In a dark photo, noise is strong compared with the contrast of the face."""
    img = drawn_face(round(pixels / FACE[2])).convert('L')
    img = np.asarray(img.filter(ImageFilter.GaussianBlur(pixels * 0.06))) * 0.35
    noise = np.random.default_rng(1).normal(0, 4, img.shape)
    noisy = (img + noise).clip(0, 255).astype(np.uint8)
    assert faces.sharpness(noisy, a_face('someone', FACE, pixels)) < faces.SHARP_ENOUGH


def test_a_blurred_face_in_front_of_a_sharp_background():
    photo = scene(1, (800, 600))
    face = drawn_face(300)
    photo.paste(face.filter(ImageFilter.GaussianBlur(12)), (20, 100))
    photo.paste(face, (450, 100))
    gray = np.asarray(photo.convert('L'))
    blurry, sharp = (faces.sharpness(gray, a_face('x', (
        (left + FACE[0] * 300) / 800, (100 + FACE[1] * 375) / 600, FACE[2] * 300 / 800,
        FACE[3] * 375 / 600))) for left in (20, 450))
    assert blurry < faces.SHARP_ENOUGH < sharp


@pytest.mark.parametrize('box', [(0, 0, 1, 1), (0.9999, 0.9999, 0.0001, 0.0001), (0, 0, 0, 0),
                                 (0.5, 0, 0.0001, 1)])
def test_the_sharpness_of_odd_boxes(box):
    assert faces.sharpness(np.asarray(scene(1).convert('L')), a_face('x', box)) >= 0


def measured_sharpness(folder, model, **changes):
    found, sharpness = {}, {}
    with open_store() as store:
        analysis = Analysis(store, folder, Settings())
        analysis.people(entry(**changes), model, found, lambda *progress: None)
        analysis.face_sharpness(entry(**changes), found, sharpness, lambda *progress: None)
    return sharpness


def test_the_sharpness_is_saved_for_each_face(folder, monkeypatch):
    model, read, decoded = ColourModel(), images.imread_bgr, []
    monkeypatch.setattr(images, 'imread_bgr',
                        lambda path, **how: decoded.append(Path(path).name) or read(path, **how))
    face_photo(folder / 'both.png', 'red', 'blue', blurred=['blue'])
    first = measured_sharpness(folder, model)
    red, blue = first['both.png']
    assert blue < faces.SHARP_ENOUGH < red and first['nobody.png'] == []
    # Once for the model, and once more if there are faces.
    assert sorted(decoded) == ['both.png', 'both.png', 'nobody.png', 'red.png', 'red.png']

    decoded.clear()
    assert measured_sharpness(folder, model) == first and decoded == []
    face_photo(folder / 'red.png', 'red', blurred=['red'])           # a changed photo
    assert measured_sharpness(folder, model)['red.png'][0] < faces.SHARP_ENOUGH
    assert decoded == ['red.png', 'red.png']
    decoded.clear()
    measured_sharpness(folder, model, version=2)                     # another version
    assert len(decoded) == 5


def test_the_sharpness_is_face_data(folder):
    measured_sharpness(folder, ColourModel())
    with open_store() as store:
        steps = {step for step, in store._query('SELECT step FROM measurement')}
        assert steps == {'faces:colours', 'faces:colours:sharpness'}
        assert store.delete_measurements(faces.STEP_PREFIX)
        assert store._query('SELECT * FROM measurement') == []


@pytest.mark.parametrize('box, cut_off', [
    ((0.4, 0.4, 0.2, 0.2), False), ((0, 0.4, 0.2, 0.2), True), ((0.4, 0, 0.2, 0.2), True),
    ((0.8, 0.4, 0.2, 0.2), True), ((0.4, 0.8, 0.2, 0.2), True),
    ((0.009, 0.4, 0.2, 0.2), True), ((0.011, 0.4, 0.2, 0.2), False),
    ((0.4, 0.789, 0.2, 0.2), False), ((0.009, 0.4, 0.1, 0.1), False)],
    ids=['middle', 'left', 'top', 'right', 'bottom', 'nearly left', 'not quite left',
         'not quite bottom', 'a smaller face'])
def test_faces_at_the_edge_are_cut_off(box, cut_off):
    assert a_face('someone', box).cut_off == cut_off
