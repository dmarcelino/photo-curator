"""What the page does with the photos that are left out, and with problems of
the saved data."""

import os
import sqlite3
import time

import pytest
from helpers import blurred, save, scene

from curator import images, store
from curator.store import data_folder


@pytest.fixture
def folder(tmp_path):
    """Two sharp photos, a duplicate and two blurry ones."""
    folder = tmp_path / 'photos'
    for name, img in (('1.jpg', scene(1)), ('2.jpg', scene(2)), ('2copy.jpg', scene(2)),
                      ('blurry1.jpg', blurred(scene(1))), ('blurry2.jpg', blurred(scene(9)))):
        save(folder / name, img)
    return folder


def left_out(app):
    return {s.filename for s in app.state['rank']['left_out']}


def top(client):
    return [(p['name'], p['score']) for p in client.get('/api/progress/rank').json['photos']]


# ----------------------------------------------------------- photos that are left out

def test_photos_that_are_left_out_get_scores_too(folder, cull, dedup, rank, client, app):
    cull(folder)
    kept = dedup(folder)
    assert rank(folder) == kept and len(kept) == 2
    assert sorted(name for name, _ in top(client)) == sorted(kept)
    assert left_out(app) == {p.name for p in folder.iterdir()} - set(kept)
    assert app.state['rank']['total'] == 2
    groups = {name: c.best for name, c in app.state['dedup']['grouping'].group_of.items()}
    assert groups['blurry1.jpg'] == '1.jpg' and groups['blurry2.jpg'] == 'blurry2.jpg'
    # What Dedup shows is about the photos that can be selected.
    assert {p['name']: p['group'] for p in app.state['dedup']['photos']} == {
        '1.jpg': 1, kept[1]: 2}


def test_stopping_after_the_top_n(folder, cull, dedup, rank, client, app, monkeypatch):
    cull(folder)
    dedup(folder)
    rank(folder)
    complete = top(client)
    save(folder / 'blurry1.jpg', blurred(scene(3)))      # so that one has to be read
    read = images.imread_bgr

    def stop_then_read(path, *options):
        app.state['rank']['cancel'] = True
        return read(path, *options)
    monkeypatch.setattr(images, 'imread_bgr', stop_then_read)
    rank(folder)
    assert app.state['rank']['status'].startswith('Stopped · ranked 2 dedup survivors')
    assert len(left_out(app)) < 3 and top(client) == complete


def test_the_top_n_is_shown_while_the_others_are_scored(folder, cull, rank, client, app, monkeypatch,
                                                        one_at_a_time):
    cull(folder)
    seen, read = [], images.imread_bgr

    def look_then_read(path, *options):
        seen.append((client.get('/api/progress/rank').json, path))
        return read(path, *options)
    monkeypatch.setattr(images, 'imread_bgr', look_then_read)
    rank(folder)
    progress = next(p for p, path in seen if path.endswith('blurry1.jpg'))
    assert progress['running'] and 'Your TOP photos are final' in progress['status']
    assert [p['score'] for p in progress['photos']] == [score for _, score in top(client)]
    assert [p['progress'] for p, _ in seen] == sorted(p['progress'] for p, _ in seen)


def test_only_blurry_photos(folder, cull, rank, client, app):
    cull(folder)
    for name in ('1.jpg', '2.jpg', '2copy.jpg'):
        client.post('/api/toggle-status', json={'path': str(folder / name), 'tier': 'blurry'})
    assert rank(folder) == [] and top(client) == []
    assert app.state['rank']['status'] == 'No images to rank'
    assert len(left_out(app)) == 5


# ----------------------------------------------------------- problems with the data

def run(client, step, folder):
    """The answer to Start, and the status once the step is done."""
    response = client.post(f'/api/run/{step}', json={'folder': str(folder)})
    deadline = time.monotonic() + 30
    while response.status_code == 200 and time.monotonic() < deadline:
        progress = client.get(f'/api/progress/{step}').json
        if not progress['running'] and progress['status'] != 'Idle':
            return response, progress['status']
        time.sleep(0.02)
    return response, None


def test_damaged_data_is_mentioned_on_every_step(folder, client):
    data_folder().mkdir(parents=True)
    (data_folder() / store.FILE_NAME).write_bytes(b'no database' * 100)
    for step in ('cull', 'dedup', 'rank'):
        _, status = run(client, step, folder)
        (kept,) = data_folder().glob('*damaged*')
        assert status.startswith('Done') and 'was damaged' in status and str(kept) in status


def newer_version():
    store.open_store().close()
    with sqlite3.connect(data_folder() / store.FILE_NAME) as db:
        db.execute('PRAGMA user_version = 99')
    db.close()


@pytest.mark.parametrize('step', ['cull', 'dedup', 'rank'])
def test_data_from_a_newer_version_stops_every_step(folder, client, app, step):
    newer_version()
    response, _ = run(client, step, folder)
    assert response.status_code == 500 and 'newer version' in response.json['error']
    assert app.state[step]['status'] == 'Idle'


@pytest.mark.skipif(os.name == 'nt' or os.geteuid() == 0,
                    reason='permissions do not restrict this user')
def test_a_data_folder_without_write_permission(folder, client, app):
    data_folder().mkdir(parents=True)
    data_folder().chmod(0o500)
    try:
        response, _ = run(client, 'cull', folder)
        assert response.status_code == 500 and str(data_folder()) in response.json['error']
        assert app.state['cull']['status'] == 'Idle'
    finally:
        data_folder().chmod(0o700)


def test_a_mark_that_cannot_be_saved_is_refused(folder, cull, client):
    cull(folder)
    newer_version()
    before = client.get('/api/progress/cull').json
    response = client.post('/api/toggle-status',
                           json={'path': str(folder / '1.jpg'), 'tier': 'blurry'})
    assert response.status_code == 500 and 'newer version' in response.json['error']
    assert client.get('/api/progress/cull').json == before
