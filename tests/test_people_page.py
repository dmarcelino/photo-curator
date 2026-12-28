"""People on the page: running it, the groups, the thumbnails, and nothing else
that changes because of it."""

import io
import os
import time

import numpy as np
import pytest
from fake_faces import PEOPLE, ColourModel, entry, face_photo
from helpers import blurred, save, scene
from PIL import Image, ImageDraw

from curator import faces, folders, images, models


@pytest.fixture
def model(monkeypatch):
    """An installed model, that finds coloured squares."""
    model = ColourModel()
    monkeypatch.setattr(faces, 'CURRENT', entry(model))
    monkeypatch.setattr(models, 'is_installed', lambda entry: True)
    monkeypatch.setattr(models, 'load', lambda entry: entry.load({}))
    return model


@pytest.fixture
def folder(tmp_path):
    folder = tmp_path / 'photos'
    face_photo(folder / '1.png', 'red', 'blue')
    face_photo(folder / '2.png', 'red', 'green', seed=2)
    face_photo(folder / '3.png', 'red', seed=3)
    face_photo(folder / '4.png', seed=4)
    save(folder / 'blurry.png', blurred(scene(5).convert('L')))
    return folder


def run(client, folder):
    """Start People like the page does, and wait for the end. Returns the status."""
    response = client.post('/api/run/people', json={'folder': str(folder)})
    assert response.json == {'ok': True}
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        progress = client.get('/api/progress/people').json
        if not progress['running'] and progress['status'] != 'Idle':
            return progress
        time.sleep(0.01)
    pytest.fail(f'People did not finish: {progress}')


def rows(client, **query):
    answer = client.get('/api/people', query_string=query).json
    return [[f['name'] for f in person] for person in answer['people']], [
        f['name'] for f in answer['small']]


# ------------------------------------------------------------------------ running it

def test_a_run(folder, client, model):
    (folder / 'broken.jpg').write_bytes(b'not a photo')
    progress = run(client, folder)
    assert progress['status'].startswith('Done') and progress['progress'] == 100
    assert '5 faces in 3 of 5 photos' in progress['status']
    assert "couldn't read 1 file: broken.jpg" in progress['status']
    assert progress['stats'] == {'images': 5, 'faces': 5}
    assert rows(client) == ([['1.png', '2.png', '3.png'], ['1.png'], ['2.png']], [])


def test_another_limit_decodes_nothing(folder, client, model, monkeypatch):
    """The same person is a bit different in each photo."""
    centre = np.eye(128, dtype=np.float32)

    def someone(bgr):
        model.calls += 1
        those = ColourModel()(bgr)
        # The similarity of two photos is 0.5.
        return [faces.Face(f.box, f.landmarks, f.pixels, f.confidence,
                           (centre[0] + centre[model.calls]) / np.sqrt(2)) for f in those[:1]]
    monkeypatch.setattr(faces, 'CURRENT', entry(someone))
    run(client, folder)
    monkeypatch.setattr(images, 'imread_bgr', None)
    assert rows(client, alike=0.45)[0] == [['1.png', '2.png', '3.png']]
    assert rows(client, alike=0.55)[0] == [['1.png'], ['2.png'], ['3.png']]
    assert rows(client) == rows(client, alike=0.4) and model.calls == 5


@pytest.mark.parametrize('alike', ['0.29', '0.61', 'nan', '-1'])
def test_a_limit_out_of_range_is_refused(client, model, alike):
    response = client.get('/api/people', query_string={'alike': alike})
    assert response.status_code == 400 and '0.3 to 0.6' in response.json['error']


def test_small_faces_are_separate(folder, client, monkeypatch, model):
    monkeypatch.setattr(faces, 'CURRENT', entry(model, smallest=61))
    run(client, folder)
    assert rows(client) == ([], ['1.png', '1.png', '2.png', '2.png', '3.png'])


def at_the_edge(path, *people):
    """A photo with a square for each person, cut off by its left edge."""
    img = scene(1, (400, 300)).convert('L').convert('RGB')
    for i, who in enumerate(people):
        ImageDraw.Draw(img).rectangle((0, 20 + 90 * i, 59, 79 + 90 * i), fill=PEOPLE[who][::-1])
    return save(path, img)


def test_people_who_are_only_partly_visible_are_separate(folder, client, model):
    """Red also has complete faces, so the one at the edge stays in that row."""
    at_the_edge(folder / '4.png', 'red', 'pink')
    at_the_edge(folder / '5.png', 'pink')
    at_the_edge(folder / '6.png', 'yellow')
    run(client, folder)
    assert rows(client) == ([['1.png', '2.png', '3.png', '4.png'], ['1.png'], ['2.png']], [])
    partly = client.get('/api/people').json['partly']
    assert [f['name'] for f in partly] == ['4.png', '5.png', '6.png']
    for face, who in zip(partly, ('pink', 'pink', 'yellow')):
        assert is_mostly(thumbnail(client, face['thumb']), who)


def test_small_faces_at_the_edge_are_only_small(folder, client, monkeypatch, model):
    monkeypatch.setattr(faces, 'CURRENT', entry(model, smallest=61))
    at_the_edge(folder / '4.png', 'pink')
    run(client, folder)
    assert '4.png' in rows(client)[1] and client.get('/api/people').json['partly'] == []


def test_nothing_was_run_yet(client, model):
    assert rows(client) == ([], [])


def test_a_stopped_run_shows_what_it_found_and_continues(folder, client, app, model, people):
    find = model.__call__

    def stop_after_two(bgr):
        app.state['people']['cancel'] = model.calls == 1
        return find(bgr)
    assert people(folder, stop_after_two) == {'1.png': 2, '2.png': 2}
    assert app.state['people']['status'].startswith('Stopped at 2/5 · 4 faces in 2 of 2 photos')
    assert rows(client)[0][0] == ['1.png', '2.png']
    run(client, folder)
    assert model.calls == 5 and rows(client)[0][0] == ['1.png', '2.png', '3.png']


def test_the_page_can_stop_it(client, app):
    assert client.post('/api/stop/people').json == {'ok': True}
    assert app.state['people']['cancel']


def test_the_same_selection_with_and_without_people(folder, client, cull, dedup, rank, model):
    def select():
        result = cull(folder), dedup(folder), rank(folder)
        return result, client.get('/api/progress/rank').json['photos']
    before = select()
    ranked = client.get('/api/progress/rank').json
    run(client, folder)
    assert client.get('/api/progress/rank').json == ranked
    assert select() == before


def test_all_photos_are_used_whatever_cull_and_dedup_say(folder, client, cull, dedup, model):
    save(folder / '1 again.png', Image.open(folder / '1.png'))
    cull(folder)
    client.post('/api/toggle-status', json={'path': str(folder / '3.png'), 'tier': 'blurry'})
    assert len(dedup(folder)) < 6
    run(client, folder)
    assert rows(client)[0][0] == ['1 again.png', '1.png', '2.png', '3.png']


# ------------------------------------------------------------- without the model files

def test_without_the_models(folder, client, app):
    assert client.get('/api/people/problem').json == {
        'problem': 'People recognition is not installed.'}
    response = client.post('/api/run/people', json={'folder': str(folder)})
    assert response.status_code == 400 and models.INSTALL in response.json['error']
    assert app.state['people']['status'] == 'Idle' and not models.models_folder().exists()


def test_with_damaged_models(folder, client, app):
    models.models_folder().mkdir(parents=True)
    path = models.models_folder() / faces.CURRENT.files[0].name
    path.write_bytes(b'damaged')
    assert str(path) in client.get('/api/people/problem').json['problem']
    response = client.post('/api/run/people', json={'folder': str(folder)})
    assert response.status_code == 400 and models.INSTALL in response.json['error']
    assert app.state['people']['status'] == 'Idle'


def test_with_the_models(client, model):
    assert client.get('/api/people/problem').json == {'problem': None}


# ------------------------------------------------------------------------ thumbnails

def thumbnail(client, url):
    response = client.get(url)
    assert response.status_code == 200 and response.headers['Cache-Control'] == 'no-store'
    img = Image.open(io.BytesIO(response.data))
    assert img.format == 'JPEG' and img.width == img.height and max(img.size) <= 160
    return img


def is_mostly(img, who):
    middle = np.asarray(img.convert('RGB'), int)[img.height // 2, img.width // 2]
    return np.abs(middle - PEOPLE[who][::-1]).max() < 40


def test_thumbnails(folder, client, app, model, monkeypatch):
    run(client, folder)
    answer = client.get('/api/people').json
    read, decoded = images.imread_bgr, []
    monkeypatch.setattr(images, 'imread_bgr',
                        lambda path, **options: decoded.append(path) or read(path, **options))
    for person, who in zip(answer['people'], ('red', 'blue', 'green')):
        for face in person:
            assert is_mostly(thumbnail(client, face['thumb']), who)
    assert len(decoded) == 3                 # once per photo with faces
    assert len(list(folders.FACE_DIR.iterdir())) == 5
    assert folders.FACE_DIR.parent == app.THUMB_DIR
    if os.name != 'nt':
        assert folders.FACE_DIR.stat().st_mode & 0o777 == 0o700


def test_a_rotated_photo_and_a_face_at_the_edge(tmp_path, client, model):
    """Stored lying on its side, with the face in a corner."""
    img = scene(1, (400, 300)).convert('L').convert('RGB')
    ImageDraw.Draw(img).rectangle((0, 240, 59, 299), fill=PEOPLE['pink'][::-1])
    exif = Image.Exif()
    exif[0x0112] = 6                         # to be shown after a quarter turn
    save(tmp_path / 'photos' / 'turned.jpg', img, exif=exif)
    run(client, tmp_path / 'photos')
    (face,) = client.get('/api/people').json['partly']
    thumb = np.asarray(thumbnail(client, face['thumb']).convert('RGB'), int)
    pink = (np.abs(thumb - PEOPLE['pink'][::-1]).max(axis=2) < 60)
    # After the turn it is in the top left corner, and the square stays in the photo.
    assert pink[:thumb.shape[0] // 2, :thumb.shape[1] // 2].all()
    assert not pink[-10:].any() and not pink[:, -10:].any()


@pytest.mark.parametrize('box, expected', [
    ((0.45, 0.3, 0.1, 0.4), (340, 40, 120)), ((0, 0, 0.1, 0.3), (0, 0, 120)),
    ((0.9, 0.7, 0.1, 0.3), (680, 80, 120)), ((0, 0, 1, 1), (300, 0, 200)),
    ((0.5, 0.5, 0, 0), (400, 100, 1))], ids=['middle', 'top left', 'bottom right', 'all', 'tiny'])
def test_the_square_around_a_face(app, box, expected):
    assert app._around(box, 800, 200) == expected


def test_what_is_not_served(folder, client, app, model, tmp_path):
    run(client, folder)
    ((face, *_), *_) = client.get('/api/people').json['people']
    path = str(folder / '1.png')

    def status(**query):
        return client.get('/api/face', query_string=query).status_code
    assert status(path=path, number=0) == status(path=path, number=1) == 200
    for number in (2, -1, 'x', ''):
        assert status(path=path, number=number) == 404
    assert status(path=path) == status(number=0) == 404
    assert status(path=str(folder / '4.png'), number=0) == 404       # no faces
    outside = face_photo(tmp_path / 'private' / '1.png', 'red')
    assert status(path=str(outside), number=0) == 404
    assert status(path=str(folder / '..' / 'private' / '1.png'), number=0) == 404
    face_photo(folder / '2.png', 'blue')                             # edited since
    assert status(path=str(folder / '2.png'), number=0) == 404
    (folder / '3.png').unlink()
    assert status(path=str(folder / '3.png'), number=0) == 404
    assert client.get(face['thumb'], headers={'Host': 'evil.example'}).status_code == 403


def test_a_photo_in_another_folder_with_the_same_name(folder, client, app, model, tmp_path):
    """Both folders may be read, but the faces are those of the last run."""
    other = tmp_path / 'other'
    face_photo(other / '1.png', 'green')
    run(client, other)
    run(client, folder)
    query = {'path': str(other / '1.png'), 'number': 0}
    assert client.get('/api/thumb', query_string=query).status_code == 200
    assert client.get('/api/face', query_string=query).status_code == 404
