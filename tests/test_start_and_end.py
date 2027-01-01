"""How every step starts, stops and fails."""

import shutil
import threading

import pytest
from fake_faces import face_photo
from helpers import save, scene, wait_until
from page_helpers import start, wait_until_done
from step_helpers import STEPS, prepare, session

from curator import models, workers
from curator.models import ModelError
from curator.store import StoreError
from web import steps


@pytest.fixture
def folder(tmp_path, model):
    folder = tmp_path / 'photos'
    face_photo(folder / '1.png', 'red', seed=1)
    face_photo(folder / '2.png', 'blue', seed=2)
    return folder


def post(client, step, folder):
    return client.post(f'/api/run/{step}', json={'folder': str(folder)})


# ------------------------------------------------------------------------- a step that fails

@pytest.fixture
def fail(monkeypatch):
    """Let the next step fail when it begins with the photos."""
    def arrange():
        def broken(*args):
            raise StoreError('the disk is full')
        monkeypatch.setattr(workers, 'for_each', broken)
    return arrange


@pytest.mark.parametrize('step', STEPS)
def test_a_step_that_fails(folder, client, fail, step):
    prepare(client, step, folder)
    fail()
    progress = start(client, step, folder)
    assert progress['running'] is False
    assert progress['status'] == 'Error: the disk is full'


@pytest.mark.parametrize('step', STEPS)
def test_a_field_says_that_a_step_failed(folder, client, fail, step):
    prepare(client, step, folder)
    fail()
    progress = start(client, step, folder)
    assert progress['status'].startswith('Error')
    assert progress['outcome'] == 'failed'


@pytest.mark.parametrize('ending, status', [
    (SystemExit(), 'Error: SystemExit'),
    (SystemExit(1), 'Error: SystemExit: 1'),
    (SystemExit('the computer shuts down'), 'Error: SystemExit: the computer shuts down'),
    (KeyboardInterrupt(), 'Error: KeyboardInterrupt'),
], ids=['without a text', 'with a number', 'with a text', 'another one'])
@pytest.mark.parametrize('step', STEPS)
def test_a_step_that_ends_with_more_than_an_error(folder, client, app, monkeypatch, step, ending,
                                                  status):
    """What isn't an Exception goes on to the thread, but the step has ended too, and failed."""
    prepare(client, step, folder)
    run, seen = threading.Thread.run, []

    def broken(*args):
        raise ending

    def note(thread):
        try:
            run(thread)
        except (SystemExit, KeyboardInterrupt) as error:     # pytest would report it
            seen.append(error)
    with monkeypatch.context() as patch:
        patch.setattr(workers, 'for_each', broken)
        patch.setattr(threading.Thread, 'run', note)
        assert post(client, step, folder).json == {'ok': True}
        wait_until(lambda: seen)
    assert (app.state[step]['running'], app.state[step]['outcome']) == (False, 'failed')
    assert client.get(f'/api/progress/{step}').json['status'] == status
    assert start(client, step, folder)['outcome'] == 'finished'      # nothing blocks the next one


# -------------------------------------------------------------------------------- how it ended

@pytest.mark.parametrize('step', STEPS)
def test_a_step_that_ran_to_its_end(folder, client, threads, fail, monkeypatch, step):
    """After one that failed, which must not be seen any more while the next one runs."""
    prepare(client, step, folder)
    assert client.get(f'/api/progress/{step}').json['outcome'] is None
    for_each = workers.for_each
    fail()
    assert start(client, step, folder)['outcome'] == 'failed'
    monkeypatch.setattr(workers, 'for_each', for_each)
    threads.hold()
    assert post(client, step, folder).json == {'ok': True}
    progress = client.get(f'/api/progress/{step}').json
    assert (progress['running'], progress['outcome']) == (True, None)
    threads.release()
    progress = wait_until_done(client, step)
    assert progress['outcome'] == 'finished' and progress['status'].startswith('Done')


@pytest.mark.parametrize('step', STEPS)
def test_a_step_that_is_stopped_while_it_runs(folder, client, monkeypatch, step):
    prepare(client, step, folder)
    for_each = workers.for_each

    def stop_first(*args, **options):
        assert client.post(f'/api/stop/{step}').json == {'ok': True}
        return for_each(*args, **options)
    monkeypatch.setattr(workers, 'for_each', stop_first)
    progress = start(client, step, folder)
    assert progress['outcome'] == 'stopped' and progress['status'].startswith('Stopped')
    monkeypatch.setattr(workers, 'for_each', for_each)
    assert start(client, step, folder)['outcome'] == 'finished'      # the Stop was for the other


def test_a_finished_cull_is_not_always_complete(folder, client, app):
    """No photo was taken in these dates. Then Dedup uses the folder, not the empty list."""
    nothing = {'start': '1990-01-01T00:00', 'end': '1990-01-02T00:00'}
    progress = start(client, 'cull', folder, **nothing)
    assert progress['outcome'] == 'finished' and not app.state['cull']['complete']
    assert start(client, 'dedup', folder)['stats']['groups'] == 2


def test_a_stopped_rank_can_be_complete(folder, client, app, monkeypatch):
    """It is stopped while it scores the photos that are left out."""
    save(folder / '3.png', scene(3, (400, 300)))
    start(client, 'cull', folder)
    for name in ('2.png', '3.png'):
        client.post('/api/toggle-status', json={'path': str(folder / name), 'tier': 'blurry'})
    whole = start(client, 'rank', folder)
    say = steps._say

    def stop(s, text):
        say(s, text)
        s['cancel'] = s['cancel'] or 'also scoring' in text
    monkeypatch.setattr(steps, '_say', stop)
    progress = start(client, 'rank', folder)
    assert progress['outcome'] == 'stopped' and app.state['rank']['complete']
    assert progress['photos'] == whole['photos'] and len(whole['photos']) == 1


# ------------------------------------------------------------------------ Stop at the start

@pytest.mark.parametrize('step', STEPS)
def test_stop_right_after_start(folder, client, threads, step):
    prepare(client, step, folder)
    threads.hold()
    assert post(client, step, folder).json == {'ok': True}
    assert client.post(f'/api/stop/{step}').json == {'ok': True}
    threads.release()
    progress = wait_until_done(client, step)
    assert progress['outcome'] == 'stopped' and progress['status'].startswith('Stopped')


# --------------------------------------------------------------------------- a second start

@pytest.mark.parametrize('running', STEPS)
def test_a_second_start_is_refused(folder, tmp_path, client, app, threads, running):
    other = tmp_path / 'other'
    save(other / 'x.jpg', scene(5, (400, 300)))
    prepare(client, 'finish', folder)        # so that nothing else is wrong with a second Finish
    threads.hold()
    assert post(client, running, folder).json == {'ok': True}
    before = session(app)
    for second in STEPS:
        response = post(client, second, folder if second == 'finish' else other)
        assert (second, response.status_code) == (second, 409)
        assert response.json == {
            'error': f'{running.capitalize()} is still running. Wait for it, or stop it first',
            'running': running, 'folder': str(folder)}
        assert session(app) == before


def test_the_same_step_goes_on_with_its_settings(folder, client, threads):
    threads.hold()
    dates = {'start': '2024-01-01T00:00', 'end': None}
    assert client.post('/api/run/cull', json={'folder': str(folder), **dates}).json == {'ok': True}
    assert post(client, 'cull', folder).status_code == 409
    threads.release()
    assert wait_until_done(client, 'cull')['range'] == dates


# --------------------------------------------------------------- a start that is refused later

# The steps that load a model, and what switches that on.
WITH_MODEL = {'rank': {'people_coverage': True}, 'finish': {}, 'people': {}}


@pytest.fixture
def ranked(folder, client):
    """All that the user can lose: a ranking, and the people that were found."""
    start(client, 'people', folder)
    start(client, 'rank', folder, people_coverage=True, suggest_brighter=True)


@pytest.mark.parametrize('step', WITH_MODEL)
@pytest.mark.parametrize('error, status', [(ModelError('a.onnx is damaged'), 400),
                                           (MemoryError(), 500)])
def test_a_model_that_cannot_be_loaded(ranked, folder, client, app, monkeypatch, step, error,
                                       status):
    if step == 'finish':
        start(client, step, folder)
    before = session(app)
    with monkeypatch.context() as patch:
        def broken(entry):
            raise error
        patch.setattr(models, 'load', broken)
        response = post(client, step, folder)
    assert response.status_code == status
    assert status == 500 or response.json['error']
    assert session(app) == before
    assert post(client, step, folder).json == {'ok': True}           # nothing blocks the next one
    assert wait_until_done(client, step)['outcome'] == 'finished'


@pytest.mark.parametrize('step', WITH_MODEL)
def test_while_a_model_is_loaded(ranked, folder, tmp_path, client, app, monkeypatch, step):
    """The step counts as running for its new folder, a Stop is kept, and the last results are
    still there."""
    if step != 'finish':                     # which only works on the ranked folder
        folder = shutil.copytree(folder, tmp_path / 'other')
    before, load, seen = session(app)[0], models.load, []

    def slowly(entry):
        if not seen:
            response = post(client, 'cull', tmp_path / 'photos')
            seen.append((response.status_code, response.json['running'], response.json['folder']))
            now = session(app)[0]
            assert now['rank']['scores'] == before['rank']['scores']
            assert now['people']['found'] == before['people']['found']
            assert client.post(f'/api/stop/{step}').json == {'ok': True}
        return load(entry)
    monkeypatch.setattr(models, 'load', slowly)
    assert client.post(f'/api/run/{step}', json={
        'folder': str(folder), **WITH_MODEL[step]}).json == {'ok': True}
    assert seen == [(409, step, str(folder))]
    progress = wait_until_done(client, step)
    assert progress['outcome'] == 'stopped' and progress['status'].startswith('Stopped')


@pytest.mark.parametrize('step', STEPS)
def test_a_thread_that_cannot_be_started(folder, client, monkeypatch, step):
    prepare(client, step, folder)
    with monkeypatch.context() as patch:
        def broken(thread):
            raise RuntimeError("can't start new thread")
        patch.setattr(threading.Thread, 'start', broken)
        assert post(client, step, folder).status_code == 500
    progress = client.get(f'/api/progress/{step}').json
    assert (progress['running'], progress['outcome']) == (False, None)
    assert start(client, step, folder)['outcome'] == 'finished'


# ------------------------------------------------------------------------ what runs next to a step

INDEPENDENT = {
    'export': ('/api/export', {'profile': 'originals'}),
    'install': ('/api/install/people', {}),
    'dates': ('/api/dates', {}),
}


@pytest.mark.parametrize('step_first', [True, False])
@pytest.mark.parametrize('other', INDEPENDENT)
@pytest.mark.parametrize('step', STEPS)
def test_something_else_runs_next_to_a_step(folder, client, monkeypatch, threads, step, other,
                                            step_first):
    monkeypatch.setattr(models, 'install', lambda entry, **options: None)
    start(client, 'rank', folder, suggest_brighter=True)             # for the export and Finish
    route, how = INDEPENDENT[other]
    if other == 'dates':
        how = {'folder': str(folder)}
    begin = [lambda: post(client, step, folder), lambda: client.post(route, json=how)]
    if other == 'export' and step == 'rank':                         # which empties what it exports
        step_first = False
    threads.hold()
    for start_it in begin if step_first else reversed(begin):
        assert start_it().json == {'ok': True}
    assert all(client.get(f'/api/progress/{name}').json['running'] for name in (step, other))
    threads.release()
    for name in (step, other):
        wait_until_done(client, name)
