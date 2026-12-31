"""Requests that come at the worst moment or from another program, and photos that can't be
read."""

import threading

import pytest
from helpers import save, scene
from page_helpers import names, photo, start, wait_for_export
from step_helpers import KnownDefect, contract

from curator import faces, pipeline


@pytest.fixture
def folder(tmp_path):
    folder = tmp_path / 'photos'
    for seed, name in enumerate(('a.jpg', 'b.jpg', 'c.jpg')):
        save(folder / name, scene(seed))
    return folder


# ------------------------------------------------------------------- requests at the same time

@pytest.mark.xfail(strict=True, raises=KnownDefect, reason=(
    'REF-009: the output folder is checked against a folder that is read before the photos'))
def test_an_export_while_another_folder_is_ranked(folder, tmp_path, client, app, monkeypatch,
                                                  in_worker):
    other = tmp_path / 'other'
    save(other / 'theirs.jpg', scene(5))
    output = other / 'exports'
    output.mkdir()
    start(client, 'rank', folder)
    problem_of, ranking = app.output_problem, []

    def rank_the_other_folder_then(*args):
        problem = problem_of(*args)
        if not ranking:
            # If so, Rank waits for this request. It takes the lock too, so look before it starts.
            locked = app._ranking_lock.locked()
            ranking.append(threading.Thread(target=in_worker(start), args=(client, 'rank', other)))
            ranking[0].start()
            if not locked:
                ranking[0].join(60)
        return problem
    monkeypatch.setattr(app, 'output_problem', rank_the_other_folder_then)
    response = client.post('/api/export', json={'profile': 'originals', 'output': str(output)})
    (thread,) = ranking
    thread.join(60)
    assert not thread.is_alive()
    if response.status_code == 200:
        wait_for_export(client)
    exported = [p.name for p in output.rglob('*') if p.is_file()]
    # It can export the photos that were ranked first, or refuse, but not write the others into
    # their own folder.
    with contract():
        assert not [name for name in exported if name.endswith('theirs.jpg')]


@pytest.mark.xfail(strict=True, raises=KnownDefect, reason=(
    "REF-009: Cull publishes a list from before the mark"))
def test_a_mark_during_the_last_refresh_of_cull(folder, client, monkeypatch):
    tiers, answers = pipeline.Analysis.tiers, []

    def mark():
        answers.append(client.post('/api/toggle-status', json={
            'path': str(folder / 'a.jpg'), 'tier': 'blurry'}))

    def then_mark(analysis):
        result = tiers(analysis)
        # Only at the end does it know all photos. The page shows the first one since the
        # refresh after it.
        if len(analysis.culled) == 3 and not threads:
            threads.append(threading.Thread(target=mark))
            threads[0].start()
            # The request takes milliseconds. It only takes longer if it has to wait for Cull.
            threads[0].join(5)
        return result
    threads = []
    monkeypatch.setattr(pipeline.Analysis, 'tiers', then_mark)
    progress = start(client, 'cull', folder)
    (thread,) = threads
    thread.join(60)
    (answer,) = answers
    assert progress['status'].startswith('Done') and answer.json['tier'] == 'blurry'
    published = photo(client.get('/api/progress/cull').json, 'a.jpg')
    with contract():
        assert (published['tier'], published['kept']) == ('blurry', False)


# -------------------------------------------------------------------- from another program

@pytest.mark.parametrize('host', ['127.0.0.1', 'localhost'])
def test_an_origin_on_another_port_is_refused(client, app, host):
    before = app.state['topn']
    response = client.post('/api/weights', json={'topn': before + 1},
                           headers={'Origin': f'http://{host}:{app.PORT + 1}'})
    assert (response.status_code, app.state['topn']) == (403, before)


@pytest.mark.parametrize('origin', ['http://127.0.0.1:{port}', 'http://localhost:{port}',
                                    'http://127.0.0.1', 'http://localhost'])
def test_an_origin_with_an_accepted_host(client, app, origin):
    """Without a port too, as in the header Host."""
    headers = {'Origin': origin.format(port=app.PORT)}
    assert client.post('/api/weights', json={}, headers=headers).status_code == 200


# ------------------------------------------------------------------- photos that can't be read

def damage(folder, *names):
    for name in names:
        (folder / name).write_bytes(b'not a photo')


@pytest.mark.parametrize('step', ['dedup', 'rank'])
def test_a_damaged_photo_is_named(folder, client, step):
    damage(folder, 'broken.jpg')
    status = start(client, step, folder)['status']
    assert status.startswith('Done')
    assert "couldn't read 1 file: broken.jpg" in status


@pytest.mark.parametrize('step', ['dedup', 'rank'])
def test_only_three_damaged_photos_are_named(folder, client, step):
    damage(folder, *(f'broken{n}.jpg' for n in range(5)))
    assert ("couldn't read 5 files: broken0.jpg, broken1.jpg, broken2.jpg and 2 more"
            in start(client, step, folder)['status'])


def test_a_rank_without_a_readable_photo_names_them(tmp_path, client):
    folder = tmp_path / 'photos'
    folder.mkdir()
    damage(folder, 'x.jpg', 'y.jpg')
    progress = start(client, 'rank', folder)
    assert progress['photos'] == []
    assert progress['status'].startswith('Done · ranked 0 ')
    assert "couldn't read 2 files: x.jpg, y.jpg" in progress['status']


def test_a_rank_with_nothing_to_rank_names_them(folder, client):
    """It still scores the photos that are left out."""
    damage(folder, 'broken.jpg')
    status = start(client, 'rank', folder, ftype='heic')['status']
    assert status == "No HEIC images to rank · couldn't read 1 file: broken.jpg"


@pytest.mark.parametrize('steps', [['dedup'], ['rank'], ['dedup', 'rank']], ids=' then '.join)
def test_what_cull_could_not_read_is_named_only_there(folder, client, steps):
    damage(folder, 'broken.jpg')
    assert "couldn't read 1 file: broken.jpg" in start(client, 'cull', folder)['status']
    for step in steps:
        status = start(client, step, folder)['status']
        assert status.startswith('Done') and "couldn't read" not in status


def test_a_photo_without_faces_only_because_of_an_error(folder, client, model, monkeypatch):
    """It was ranked, so it isn't one that couldn't be read."""
    damage(folder, 'broken.jpg')
    measuring = faces.measuring

    def fail_for_b(model):
        measure = measuring(model)

        def failing(path):
            if path.name == 'b.jpg':
                raise ValueError('no faces')
            return measure(path)
        return failing
    monkeypatch.setattr(faces, 'measuring', fail_for_b)
    progress = start(client, 'rank', folder, people_coverage=True)
    assert sorted(names(progress)) == ['a.jpg', 'b.jpg', 'c.jpg']
    assert "couldn't read 1 file: broken.jpg ·" in progress['status']
    assert "couldn't look for faces in 1 photo ·" in progress['status']


@pytest.mark.parametrize('step', ['dedup', 'rank'])
def test_nothing_is_named_when_all_can_be_read(folder, client, step):
    assert "couldn't" not in start(client, step, folder)['status']
