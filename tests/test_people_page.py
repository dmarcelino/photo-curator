"""People on the page: running it, the groups, the thumbnails, and nothing else
that changes because of it."""

import io
import os
import shutil
import sqlite3
import threading

import numpy as np
import pytest
from fake_faces import PEOPLE, ColourModel, entry, face_photo, finder_entry
from helpers import blurred, save, scene
from page_helpers import start
from PIL import Image, ImageDraw

from curator import dates, faces, images, models, paths, store as saved_data
from curator.paths import data_folder
from curator.pipeline import Analysis, Settings
from curator.store import Store, StoreError, open_store
from web import pictures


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
    """Start People like the page does, and wait for the end. Returns the progress."""
    return start(client, 'people', folder)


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


def test_another_limit_decodes_nothing(folder, client, model, monkeypatch, one_at_a_time):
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


def test_a_stopped_run_shows_what_it_found_and_continues(folder, client, app, model, people,
                                                         one_at_a_time):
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
    answer = client.get('/api/people/problem').json
    assert answer['problem'] == 'People recognition is not installed.' and answer['can_install']
    (file,) = answer['files']                            # only what isn't part of the app
    assert file == {
        'name': 'face_recognition_sface_2021dec.onnx', 'title': 'SFace, which tells people apart',
        'size': '38.7 MB', 'licence': 'Apache 2.0', 'host': 'media.githubusercontent.com',
        'url': faces.CURRENT.files[1].url}
    assert answer['folder'] == str(models.models_folder())
    response = client.post('/api/run/people', json={'folder': str(folder)})
    assert response.status_code == 400 and 'Press Install' in response.json['error']
    assert app.state['people']['status'] == 'Idle' and not models.models_folder().exists()


def test_with_damaged_models(folder, client, app):
    models.models_folder().mkdir(parents=True)
    path = models.models_folder() / faces.CURRENT.files[1].name
    path.write_bytes(b'damaged')
    answer = client.get('/api/people/problem').json
    assert str(path) in answer['problem'] and answer['can_install'] and len(answer['files']) == 1
    response = client.post('/api/run/people', json={'folder': str(folder)})
    assert response.status_code == 400 and 'Press Install' in response.json['error']
    assert app.state['people']['status'] == 'Idle'


def test_with_a_damaged_file_of_the_app(folder, client, app, tmp_path, monkeypatch):
    """Installing can't repair it, so nothing offers that."""
    monkeypatch.setattr(models, 'INCLUDED', tmp_path)
    answer = client.get('/api/people/problem').json
    assert 'Download Photo Curator again.' in answer.pop('problem')
    assert answer == {'can_install': False}
    for step in ('run', 'install'):
        response = client.post(f'/api/{step}/people', json={'folder': str(folder)})
        assert response.status_code == 400
        assert response.json['error'].endswith('Download Photo Curator again.')
    assert app.state['people']['status'] == app.state['install']['status'] == 'Idle'


def test_with_the_models(client, model):
    assert client.get('/api/people/problem').json == {'problem': None, 'can_install': False}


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
    assert len(list(paths.face_folder().iterdir())) == 5
    assert paths.face_folder().parent == paths.cache_folder()
    if os.name != 'nt':
        assert paths.face_folder().stat().st_mode & 0o777 == 0o700


def test_a_cache_folder_that_the_system_removed_comes_back(folder, client, model):
    """As private as before: the page goes on for days, and the system cleans its temporary
    folder meanwhile."""
    run(client, folder)
    thumb = client.get('/api/people').json['people'][0][0]['thumb']
    paths.cache_folder().rmdir()
    thumbnail(client, thumb)
    if os.name != 'nt':
        for place in paths.cache_folder(), paths.face_folder():
            assert place.stat().st_mode & 0o777 == 0o700


def test_the_cache_folder_of_this_run_does_not_come_back(folder, client, model, monkeypatch):
    """It was removed because the app ends. A new one would stay."""
    run(client, folder)
    thumb = client.get('/api/people').json['people'][0][0]['thumb']
    monkeypatch.setattr(paths, '_instead', paths.cache_folder())
    paths.cache_folder().rmdir()
    assert client.get(thumb).status_code == 404 and not paths.cache_folder().exists()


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
def test_the_square_around_a_face(box, expected):
    assert pictures._around(box, 800, 200) == expected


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


# --------------------------------------------------------------------- ignored people

def ignore(client, *those, ignored=True):
    """The request of the page for some faces of /api/people."""
    return client.post('/api/people/ignore', json={
        'faces': [{'path': f['path'], 'number': f['number']} for f in those], 'ignored': ignored})


def shown(client, **query):
    """The people who count and those who are ignored, each as a list of their photos."""
    answer = client.get('/api/people', query_string=query).json
    return tuple([[f['name'] for f in person] for person in answer[section]]
                 for section in ('people', 'ignored'))


RED, BLUE, GREEN = ['1.png', '2.png', '3.png'], ['1.png'], ['2.png']


def test_ignoring_and_undoing(folder, client, model):
    run(client, folder)
    red, blue, green = client.get('/api/people').json['people']
    assert not any(f['ignored'] for f in red)
    assert ignore(client, *red).json == {'ok': True}
    assert ignore(client, *blue).json == {'ok': True}
    assert shown(client) == ([GREEN], [RED, BLUE])
    assert all(f['ignored'] for f in client.get('/api/people').json['ignored'][0])
    assert ignore(client, *red, ignored=False).json == {'ok': True}
    assert shown(client) == ([RED, GREEN], [BLUE])
    assert client.get('/api/people').json['people'] == [red, green]


def test_ignored_people_after_a_restart(folder, client, app, model):
    run(client, folder)
    ignore(client, *client.get('/api/people').json['people'][0])
    app.state['people'].update(found={}, ignored={})
    assert shown(client) == ([], [])
    run(client, folder)
    assert shown(client) == ([BLUE, GREEN], [RED])


def test_a_new_photo_of_an_ignored_person(folder, client, model):
    run(client, folder)
    ignore(client, *client.get('/api/people').json['people'][0])
    face_photo(folder / '5.png', 'red', seed=5)
    run(client, folder)
    assert shown(client) == ([[*RED, '5.png'], BLUE, GREEN], [])
    red = client.get('/api/people').json['people'][0]
    assert [f['ignored'] for f in red] == [True, True, True, False]
    ignore(client, *red)
    assert shown(client) == ([BLUE, GREEN], [[*RED, '5.png']])


def test_an_ignored_row_that_splits(folder, client, model, monkeypatch, one_at_a_time):
    centre = np.eye(128, dtype=np.float32)

    def someone(bgr):                        # each photo is a bit different: similarity 0.5
        model.calls += 1
        return [faces.Face(f.box, f.landmarks, f.pixels, f.confidence,
                           (centre[0] + centre[model.calls]) / np.sqrt(2))
                for f in ColourModel()(bgr)[:1]]
    monkeypatch.setattr(faces, 'CURRENT', entry(someone))
    run(client, folder)
    ignore(client, *client.get('/api/people').json['people'][0])
    assert shown(client) == ([], [RED])
    assert shown(client, alike=0.55) == ([], [[name] for name in RED])


def test_another_folder_with_the_same_photos(folder, client, model, tmp_path):
    run(client, folder)
    ignore(client, *client.get('/api/people').json['people'][0])
    shutil.copytree(folder, tmp_path / 'copy')
    run(client, tmp_path / 'copy')
    assert shown(client) == ([RED, BLUE, GREEN], [])
    run(client, folder)
    assert shown(client) == ([BLUE, GREEN], [RED])


def test_ignoring_changes_nothing_else(folder, client, cull, dedup, rank, model):
    cull(folder), dedup(folder), rank(folder), run(client, folder)
    steps = [client.get(f'/api/progress/{step}').json for step in ('cull', 'dedup', 'rank',
                                                                    'people')]
    before = client.get('/api/people').json
    ignore(client, *before['people'][0])
    assert steps == [client.get(f'/api/progress/{step}').json
                     for step in ('cull', 'dedup', 'rank', 'people')]
    after = client.get('/api/people').json
    assert after['people'] == before['people'][1:]


@pytest.mark.parametrize('change', [
    {'number': 2}, {'number': -1}, {'number': '0'}, {'number': True}, {'number': None},
    {'path': '4.png'}, {'path': 'missing.png'}, {'path': None}, {'path': '../other/1.png'}])
def test_a_request_with_an_unknown_face_changes_nothing(folder, client, model, change):
    face_photo(folder.parent / 'other' / '1.png', 'red')
    run(client, folder)
    red = client.get('/api/people').json['people'][0]
    if change.get('path'):
        change = {'path': str(folder / change['path'])}
    response = ignore(client, *red, {**red[0], **change})
    assert response.status_code == 404 and 'run People again' in response.json['error']
    assert shown(client) == ([RED, BLUE, GREEN], [])
    with open_store() as store:
        assert store._query('SELECT * FROM ignored_face') == []


@pytest.mark.parametrize('request_', [
    {}, {'faces': [], 'ignored': True}, {'faces': 'x', 'ignored': True}, {'faces': [{}]},
    {'faces': [{}], 'ignored': 'yes'}])
def test_an_incomplete_request(client, model, request_):
    assert client.post('/api/people/ignore', json=request_).status_code == 400


def test_nothing_was_found_yet(client, model):
    assert ignore(client, {'path': '1.png', 'number': 0}).status_code == 404
    response = client.post('/api/people/ignore', json={'faces': ['x'], 'ignored': True})
    assert response.status_code == 404


def test_ignoring_that_cannot_be_saved(folder, client, model, monkeypatch):
    """Another program keeps the data locked."""
    run(client, folder)
    red = client.get('/api/people').json['people'][0]
    monkeypatch.setattr(saved_data, '_WAIT', 0.1)
    other = sqlite3.connect(data_folder() / saved_data.FILE_NAME, isolation_level=None)
    other.execute('BEGIN IMMEDIATE')
    response = ignore(client, *red)
    assert response.status_code == 500 and 'another program' in response.json['error']
    assert shown(client) == ([RED, BLUE, GREEN], [])
    other.close()
    assert ignore(client, *red).json == {'ok': True} and shown(client) == ([BLUE, GREEN], [RED])


def test_a_photo_that_was_edited_and_measured_again(folder, client, cull, model):
    """The number would belong to another face."""
    run(client, folder)
    red = client.get('/api/people').json['people'][0]
    face_photo(folder / '3.png', 'green', seed=8)
    cull(folder)
    response = ignore(client, *red)
    assert response.status_code == 500 and '3.png has changed' in response.json['error']
    assert shown(client) == ([RED, BLUE, GREEN], [])


# ------------------------------------------------------------------ deleting face data

def delete(client):
    return client.post('/api/people/delete')


def saved(table, columns='*', where='1'):
    with open_store() as store:
        return store._query(f'SELECT {columns} FROM {table} WHERE {where}')


def test_deleting_face_data(folder, client, app, cull, model):
    cull(folder)
    client.post('/api/toggle-status', json={'path': str(folder / '1.png'), 'tier': 'blurry'})
    marks, measured = saved('mark'), saved('measurement')
    assert len(marks) == 1 and measured
    run(client, folder)
    red, *_ = client.get('/api/people').json['people']
    ignore(client, *red)
    assert client.get(red[0]['thumb']).status_code == 200 and list(paths.face_folder().iterdir())
    assert saved('ignored_face') and len(saved('measurement')) > len(measured)

    assert delete(client).json == {'deleted': True, 'damaged': []}
    assert saved('ignored_face') == [] and not paths.face_folder().exists()
    assert saved('measurement') == measured and saved('mark') == marks
    # Nor is anything left in the running app.
    assert client.get('/api/people').json == {
        'people': [], 'ignored': [], 'partly': [], 'small': [], 'order': 'date',
        'ranked': False, 'decisions': {'included': [], 'removed': []}}
    assert client.get(red[0]['thumb']).status_code == 404 and not paths.face_folder().exists()
    assert ignore(client, *red).status_code == 404 and saved('ignored_face') == []
    assert client.get('/api/progress/people').json['stats'] == {'images': 0, 'faces': 0}

    before = model.calls
    assert run(client, folder)['stats']['faces'] == 5 and model.calls > before
    assert shown(client) == ([RED, BLUE, GREEN], [])


def test_deleting_face_data_from_looking_for_crops(folder, client):
    with open_store() as store:
        analysis = Analysis(store, folder, Settings())
        analysis.where_faces_are(finder_entry(), finder_entry().load({}), {}, lambda *a: None)
    assert saved('measurement', where="step LIKE 'faces:found%'")
    assert delete(client).json['deleted'] and saved('measurement') == []


def test_deleting_face_data_after_rank(folder, client, app, cull, dedup, model):
    cull(folder), dedup(folder)

    def ranked():
        return start(client, 'rank', folder, people_coverage=True)
    before = ranked()
    assert before['coverage']['applied']
    assert delete(client).status_code == 200
    after = client.get('/api/progress/rank').json
    assert not after['coverage']['applied'] and after['photos']
    assert app.state['rank']['people'] is app.state['rank']['covered'] is None
    assert ranked()['coverage'] == before['coverage']


@pytest.mark.parametrize('step', ['cull', 'dedup', 'rank', 'finish', 'people', 'export'])
def test_face_data_is_not_deleted_while_a_step_runs(folder, client, app, model, step):
    run(client, folder)
    before = saved('measurement')
    app.state[step]['running'] = True
    response = delete(client)
    assert response.status_code == 400 and 'stop it first' in response.json['error']
    app.state[step]['running'] = False
    assert saved('measurement') == before and len(client.get('/api/people').json['people']) == 3


def test_no_face_data_to_delete(client):
    assert delete(client).json == {'deleted': False, 'damaged': []}
    assert not data_folder().exists()


def test_another_site_cannot_delete_face_data(folder, client, model):
    run(client, folder)
    before = saved('measurement')
    for headers in ({'Origin': 'https://evil.example'}, {'Host': 'evil.example'}):
        assert client.post('/api/people/delete', headers=headers).status_code == 403
    assert client.get('/api/people/delete').status_code == 405
    assert saved('measurement') == before


def test_face_data_that_cannot_be_deleted(folder, client, model, monkeypatch):
    run(client, folder)
    thumb = client.get('/api/people').json['people'][0][0]['thumb']
    client.get(thumb)

    def fail(self, prefix):
        raise StoreError("Another program is using the saved data")
    monkeypatch.setattr(Store, 'delete_measurements', fail)
    response = delete(client)
    assert response.status_code == 500 and 'Another program is using' in response.json['error']
    # The rest is gone.
    assert not paths.face_folder().exists() and client.get('/api/people').json['people'] == []


def test_a_damaged_file_can_still_have_face_data(folder, client, model):
    run(client, folder)
    damaged = data_folder() / 'photo-curator-damaged-1.db'
    damaged.write_bytes(b'damaged')
    assert delete(client).json == {'deleted': True, 'damaged': [str(damaged)]} and damaged.exists()


def test_a_thumbnail_that_is_being_made_does_not_come_back(folder, client, model, monkeypatch,
                                                           in_worker):
    run(client, folder)
    thumb = client.get('/api/people').json['people'][0][0]['thumb']
    decoding, go_on, read = threading.Event(), threading.Event(), images.imread_bgr

    @in_worker
    def slowly(*args, **options):
        decoding.set()
        assert go_on.wait(30)
        return read(*args, **options)
    monkeypatch.setattr(images, 'imread_bgr', slowly)
    threads = [threading.Thread(target=client.get, args=(thumb,)),
               threading.Thread(target=delete, args=(client,))]
    threads[0].start()
    assert decoding.wait(30)
    threads[1].start()
    threads[1].join(0.3)
    go_on.set()
    for thread in threads:
        thread.join(30)
    assert not paths.face_folder().exists() and client.get(thumb).status_code == 404


def test_faces_of_a_ranked_folder_are_in_the_order_of_the_ranking(folder, client, model):
    """For the people and for those who are ignored. A folder that isn't ranked has them by
    date, which is by name here because these photos have none, and so has one of which
    another folder is ranked."""
    def faces(those='people'):
        return client.get('/api/people').json[those][0]

    def photos(those='people'):
        return [face['name'] for face in faces(those)]
    run(client, folder)
    assert photos() == ['1.png', '2.png', '3.png']
    page = start(client, 'rank', folder)
    ranked = [p['name'] for p in page['photos'] if p['name'] in ('1.png', '2.png', '3.png')]
    assert photos() == ranked != ['1.png', '2.png', '3.png']
    assert ignore(client, *faces()).json == {'ok': True}
    assert photos('ignored') == ranked

    other = folder.parent / 'other'
    shutil.copytree(folder, other)
    run(client, other)                       # nobody is ignored there
    assert photos() == ['1.png', '2.png', '3.png']


def test_faces_in_the_order_of_the_dates(tmp_path, client, model):
    """Within each row, oldest first, and a photo without a date last. The rows stay. Without
    a ranking that is the only order, and with one the app uses it when it is asked for."""
    folder = tmp_path / 'photos'
    face_photo(folder / '1.png', 'red', 'blue', taken='2024:06:03 10:00:00')
    face_photo(folder / '2.png', 'red', 'green', seed=2)
    face_photo(folder / '3.png', 'red', seed=3, taken='2024:06:01 10:00:00')
    face_photo(folder / '4.png', 'red', 'blue', seed=4, taken='2024:06:02 10:00:00')

    def shown(**query):
        answer = client.get('/api/people', query_string=query).json
        return ([[face['name'] for face in person] for person in answer['people']],
                answer['order'], answer['ranked'])
    by_date = [['3.png', '4.png', '1.png', '2.png'], ['4.png', '1.png'], ['2.png']]
    run(client, folder)
    assert shown() == shown(order='rank') == shown(order='date') == (by_date, 'date', False)

    page = start(client, 'rank', folder)
    ranked = [p['name'] for p in page['photos']]
    rows, order, is_ranked = shown()
    assert (order, is_ranked) == ('rank', True) and shown(order='rank')[0] == rows
    assert rows[0] == ranked and rows[0] != by_date[0]
    assert [sorted(row) for row in rows] == [sorted(row) for row in by_date]
    assert shown(order='date') == (by_date, 'date', True)
    red, *_ = client.get('/api/people', query_string={'order': 'date'}).json['people']
    assert ignore(client, *red).json == {'ok': True}
    answer = client.get('/api/people', query_string={'order': 'date'}).json
    assert [face['name'] for face in answer['ignored'][0]] == by_date[0]

    response = client.get('/api/people', query_string={'order': 'name'})
    assert (response.status_code, response.json) == (400, {
        'error': 'The order is by rank or by date'})


def test_people_reads_the_dates_once(folder, client, model, monkeypatch):
    """The answer with the people opens no file: the step has read the dates before."""
    run(client, folder)
    monkeypatch.setattr(dates, 'read', None)
    assert client.get('/api/people', query_string={'order': 'date'}).status_code == 200


def test_the_people_of_rank_are_in_the_order_of_their_dates(tmp_path, client, model):
    """Rank with People Coverage finds the people itself. People then shows them with the dates
    of that folder, and not with those that it read for another one with the same names."""
    def photos(folder, *days):
        for number, day in enumerate(days, 1):
            face_photo(folder / f'{number}.png', 'red', seed=number,
                       taken=day and f'2024:06:0{day} 10:00:00')
        return folder
    other = photos(tmp_path / 'other', 1, 2, 3)
    folder = photos(tmp_path / 'photos', 3, None, 1)
    run(client, other)
    start(client, 'rank', folder, people_coverage=True)
    answer = client.get('/api/people', query_string={'order': 'date'}).json
    assert (answer['order'], answer['ranked']) == ('date', True)
    assert [[face['name'] for face in person] for person in answer['people']] == [
        ['3.png', '1.png', '2.png']]
    assert all(str(folder) in face['path'] for face in answer['people'][0])
