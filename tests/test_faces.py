"""Finding faces: the adapter for the real models, and what is saved for a photo."""

import os
from pathlib import Path

import cv2
import numpy as np
import pytest
from fake_faces import ColourModel, a_face, drawn_face, entry, face_photo
from helpers import blurred, raw_photo, save, scene
from PIL import Image

from curator import faces, images, models
from curator.measure import CHANGED, UNREADABLE
from curator.pipeline import Analysis, Settings, Stopped, run
from curator.store import default_data_folder, open_store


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


# ------------------------------------------------------------------- the real models

@pytest.fixture(scope='module')
def real_contents():
    """The files of the current models, from where the app has them, or from the
    folder in PHOTOCURATOR_TEST_MODELS."""
    folder = Path(os.environ.get('PHOTOCURATOR_TEST_MODELS') or default_data_folder() / 'models')
    try:
        return {f.name: (folder / f.name).read_bytes() for f in faces.CURRENT.files}
    except OSError:
        pytest.skip(f'the models are not installed in {folder}')


@pytest.fixture
def real_model(real_contents):
    models.models_folder().mkdir(parents=True)
    for name, content in real_contents.items():
        (models.models_folder() / name).write_bytes(content)
    return models.load(faces.CURRENT)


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


def test_a_stopped_run_continues(folder):
    def stop(done, total, photo):
        if done == 2:
            raise Stopped
    model = ColourModel()
    assert find(folder, model, stop)[0] == {'both.png': 2, 'nobody.png': 0} and model.calls == 2
    assert find(folder, model)[0] == EXPECTED and model.calls == 3


def test_a_photo_that_changes_meanwhile(folder):
    def change(bgr):
        face_photo(folder / 'red.png', 'green', 'blue')
        return []
    found, problems = find(folder, change)
    assert problems == {'red.png': CHANGED} and 'red.png' not in found


def test_a_model_that_fails_for_one_photo(folder):
    colours = ColourModel()

    def fail_once(bgr):
        if not colours.calls:
            colours.calls = 1
            raise cv2.error('an odd photo')
        return colours(bgr)
    found, problems = find(folder, fail_once)
    assert set(found) == {'nobody.png', 'red.png'} and problems == {'both.png': UNREADABLE}


@pytest.mark.parametrize('box, cut_off', [
    ((0.4, 0.4, 0.2, 0.2), False), ((0, 0.4, 0.2, 0.2), True), ((0.4, 0, 0.2, 0.2), True),
    ((0.8, 0.4, 0.2, 0.2), True), ((0.4, 0.8, 0.2, 0.2), True),
    ((0.009, 0.4, 0.2, 0.2), True), ((0.011, 0.4, 0.2, 0.2), False),
    ((0.4, 0.789, 0.2, 0.2), False), ((0.009, 0.4, 0.1, 0.1), False)],
    ids=['middle', 'left', 'top', 'right', 'bottom', 'nearly left', 'not quite left',
         'not quite bottom', 'a smaller face'])
def test_faces_at_the_edge_are_cut_off(box, cut_off):
    assert a_face('someone', box).cut_off == cut_off
