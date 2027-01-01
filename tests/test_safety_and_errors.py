"""Requests that come at the worst moment or from another program, and photos that can't be
read."""

import re
import threading

import pytest
from helpers import save, scene
from page_helpers import names, photo, start, wait_for_export

from curator import faces, pipeline
from web import session


@pytest.fixture
def folder(tmp_path):
    folder = tmp_path / 'photos'
    for seed, name in enumerate(('a.jpg', 'b.jpg', 'c.jpg')):
        save(folder / name, scene(seed))
    return folder


# ------------------------------------------------------------------- requests at the same time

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
            locked = session._ranking_lock.locked()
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
    # It exports the photos that were ranked first, and doesn't write the others into their own
    # folder.
    assert not [name for name in exported if name.endswith('theirs.jpg')]
    assert sorted(name[4:] for name in exported) == ['a.jpg', 'b.jpg', 'c.jpg']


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
            # The request takes milliseconds, but has to wait until Cull has published its list.
            threads[0].join(0.3)
        return result
    threads = []
    monkeypatch.setattr(pipeline.Analysis, 'tiers', then_mark)
    progress = start(client, 'cull', folder)
    (thread,) = threads
    thread.join(60)
    (answer,) = answers
    assert progress['status'].startswith('Done') and answer.json['tier'] == 'blurry'
    answer = client.get('/api/progress/cull').json
    published = photo(answer, 'a.jpg')
    assert (published['tier'], published['kept']) == ('blurry', False)
    assert answer['stats'] == {'images': 3, 'sharp': 2, 'soft': 0, 'blurry': 1}


# -------------------------------------------------------------------- from another program

@pytest.mark.parametrize('host', ['127.0.0.1', 'localhost'])
def test_an_origin_on_another_port_is_refused(client, app, host):
    before = app.state['settings'].top
    response = client.post('/api/weights', json={'topn': before + 1},
                           headers={'Origin': f'http://{host}:{app.PORT + 1}'})
    assert (response.status_code, app.state['settings'].top) == (403, before)


@pytest.mark.parametrize('origin', ['http://127.0.0.1:{port}', 'http://localhost:{port}'])
def test_an_origin_with_the_port_of_the_app(client, app, origin):
    headers = {'Origin': origin.format(port=app.PORT)}
    assert client.post('/api/weights', json={}, headers=headers).status_code == 200


@pytest.mark.parametrize('origin', ['http://127.0.0.1', 'http://localhost'])
@pytest.mark.parametrize('address', ['/api/stop/cull', '/api/people/delete', '/api/weights'])
def test_a_page_on_port_80_is_refused(client, app, origin, address):
    """A browser leaves out the port 80 in Origin. Such a page is another program's, and the
    requests that need no JSON content are refused too."""
    before = app.state['settings'].top
    response = client.post(address, headers={'Origin': origin})
    assert (response.status_code, app.state['settings'].top) == (403, before)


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


@pytest.mark.parametrize('seeds, damaged, counted', [
    ((1, 2, 3), ['broken.jpg'], "3 unique of 3 (100%) · 0 dupes · couldn't read 1 file: broken.jpg"
                                " · the photo that wasn't compared is kept too"),
    ((1, 1, 3), ['broken.jpg'], "2 unique of 3 (67%) · 1 dupes · couldn't read 1 file: broken.jpg"
                                " · the photo that wasn't compared is kept too"),
    ((), ['x.jpg', 'y.jpg'], "0 unique of 0 (0%) · 0 dupes · couldn't read 2 files: x.jpg, y.jpg"
                             " · the 2 photos that weren't compared are kept too"),
    ((1, 2, 3), [], '3 unique of 3 (100%) · 0 dupes'),
    ((1, 1, 3), [], '2 unique of 3 (67%) · 1 dupes'),
], ids=['one damaged', 'and two alike', 'only damaged', 'none damaged', 'none, and two alike'])
def test_dedup_counts_only_what_it_could_read(tmp_path, client, seeds, damaged, counted):
    folder = tmp_path / 'photos'
    folder.mkdir()
    for number, seed in enumerate(seeds):
        photo = scene(seed)
        photo.putpixel((0, 0), (number, 0, 0))         # no two files are the same
        save(folder / f'{number}.jpg', photo)
    damage(folder, *damaged)
    progress = start(client, 'dedup', folder)
    assert re.fullmatch(rf'Done in \d+s · {re.escape(counted)}', progress['status'])
    # Only the numbers of the sentence leave them out: each still has a card and a group, and goes
    # on to Rank. So the sentence says that they are kept too.
    assert set(damaged) <= set(names(progress))
    assert progress['stats']['groups'] == len(set(seeds)) + len(damaged)
    if damaged:
        assert f': {", ".join(damaged)}' in start(client, 'rank', folder)['status']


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
    status = start(client, 'rank', folder, type='heic')['status']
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
