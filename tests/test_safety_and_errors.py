"""Requests that come at the worst moment or from another program, and photos that can't be
read."""

import threading

import pytest
from helpers import save, scene
from page_helpers import photo, start, wait_for_export
from step_helpers import KnownDefect, contract

from curator import pipeline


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

@pytest.mark.xfail(strict=True, raises=KnownDefect, reason=(
    'REF-009: only the name of the host in Origin is compared, not its port'))
@pytest.mark.parametrize('host', ['127.0.0.1', 'localhost'])
def test_an_origin_on_another_port_is_refused(client, app, host):
    before = app.state['topn']
    response = client.post('/api/weights', json={'topn': before + 1},
                           headers={'Origin': f'http://{host}:{app.PORT + 1}'})
    with contract():
        assert (response.status_code, app.state['topn']) == (403, before)


@pytest.mark.parametrize('origin', ['http://127.0.0.1:{port}', 'http://localhost:{port}',
                                    'http://127.0.0.1', 'http://localhost'])
def test_an_origin_with_an_accepted_host(client, app, origin):
    """Without a port too, as in the header Host."""
    headers = {'Origin': origin.format(port=app.PORT)}
    assert client.post('/api/weights', json={}, headers=headers).status_code == 200


# ------------------------------------------------------------------- photos that can't be read

@pytest.mark.xfail(strict=True, raises=KnownDefect, reason=(
    "REF-009: only Cull and People name the photos that they couldn't read"))
@pytest.mark.parametrize('step', ['dedup', 'rank'])
def test_a_damaged_photo_is_named(folder, client, step):
    (folder / 'broken.jpg').write_bytes(b'not a photo')
    status = start(client, step, folder)['status']
    assert status.startswith('Done')
    with contract():
        assert 'broken.jpg' in status
