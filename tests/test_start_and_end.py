"""How every step starts, stops and fails."""

import pytest
from fake_faces import face_photo
from helpers import save, scene
from page_helpers import start, wait_until_done
from step_helpers import STEPS, KnownDefect, contract, prepare, session

from curator import workers
from curator.store import StoreError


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


@pytest.mark.xfail(strict=True, raises=KnownDefect, reason=(
    'REF-007: only the text of the status says that a step failed'))
@pytest.mark.parametrize('step', STEPS)
def test_a_field_says_that_a_step_failed(folder, client, fail, step):
    prepare(client, step, folder)
    fail()
    progress = start(client, step, folder)
    assert progress['status'].startswith('Error')
    with contract():
        assert progress.get('outcome') == 'failed'


# ------------------------------------------------------------------------ Stop at the start

LOSES_STOP = pytest.mark.xfail(strict=True, raises=KnownDefect, reason=(
    'REF-007: the step forgets a Stop that comes before its thread begins'))


@pytest.mark.parametrize('step', [
    step if step == 'rank' else pytest.param(step, marks=LOSES_STOP) for step in STEPS])
def test_stop_right_after_start(folder, client, threads, step):
    prepare(client, step, folder)
    threads.hold()
    assert post(client, step, folder).json == {'ok': True}
    assert client.post(f'/api/stop/{step}').json == {'ok': True}
    threads.release()
    status = wait_until_done(client, step)['status']
    assert status.startswith(('Stopped', 'Done'))
    with contract():
        assert status[:7] == 'Stopped'


# --------------------------------------------------------------------------- a second start

@pytest.mark.xfail(strict=True, raises=KnownDefect, reason=(
    'REF-007: a step starts although another one is running'))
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
        with contract():
            assert (second, response.status_code) == (second, 409)
            assert response.is_json and running in response.get_data(as_text=True).lower()
            assert session(app) == before
