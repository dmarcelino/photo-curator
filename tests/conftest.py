import functools
import json
import logging
import os
import threading
from dataclasses import replace

# Before numpy is loaded, here and in every program that a test starts: else each of them starts
# a thread per processor core, which the tests don't need and which slows them down when they
# run in several processes.
os.environ.setdefault('OPENBLAS_NUM_THREADS', '1')
os.environ.setdefault('OMP_NUM_THREADS', '1')

import pytest
from fake_faces import BodyModel, ColourModel, body_entry, entry, finder_entry
from page_helpers import wait_for_export
from step_helpers import run_here

from curator import (bodies, cli, crops, export as export_module, faces, models, paths,
                     workers)
from web import app as web_app, session


@pytest.fixture(scope='session', autouse=True)
def the_real_recent_folders_stay():
    """Fail at the end if the file changed in which the app really keeps the recent folders: then
    a test was not kept away from it. Only looks at its time and size."""
    file = paths.recents_file()              # `app` hasn't redirected it yet

    def look():
        try:
            info = file.stat()
        except FileNotFoundError:
            return None
        return info.st_mtime_ns, info.st_size
    before = look()
    yield
    assert look() == before, ('The real list of recent folders changed while the tests ran. Unless '
                              'you used the app meanwhile, a test wrote to it.')


@pytest.fixture(autouse=True)
def app(tmp_path_factory, monkeypatch):
    """The app with fresh state, kept away from the real home, data and temp folders."""
    private = tmp_path_factory.mktemp('app')
    thumbs = private / 'thumbs'
    thumbs.mkdir()
    monkeypatch.setenv('PHOTOCURATOR_DATA', str(private / 'data'))
    monkeypatch.setattr(paths, 'recents_file', lambda: private / 'recents.json')
    monkeypatch.setattr(paths, 'cache_folder', lambda: thumbs)       # face_folder() is in it
    (private / 'Downloads').mkdir()
    monkeypatch.setattr(export_module, 'downloads_folder', lambda: private / 'Downloads')
    session.reset_state()
    return web_app


@pytest.fixture
def client(app):
    client = app.app.test_client()
    client.environ_base['HTTP_HOST'] = f'127.0.0.1:{app.PORT}'
    return client


@pytest.fixture
def command(capsys):
    """Run a command with --json. Returns the exit code, the document and the messages."""
    def call(*args):
        capsys.readouterr()
        try:
            code = cli.main(['run', *map(str, args), '--json'])
        except SystemExit as end:
            code = end.code
        out, err = capsys.readouterr()
        return code, json.loads(out) if out else None, err
    yield call
    logging.getLogger().handlers[:] = [
        h for h in logging.getLogger().handlers if not isinstance(h.formatter, cli._Printable)]


@pytest.fixture
def one_at_a_time(monkeypatch):
    """For tests that depend on which photo is being measured."""
    monkeypatch.setattr(workers, 'photos_at_once', lambda: 1)


@pytest.fixture
def in_worker():
    """Wrap a function that a test puts in place of a reader or a model. The app takes any
    exception in there for a photo that can't be read, also that of a failed assert. This
    raises the first one again when the test ends, so the worker has to be done by then."""
    raised = []

    def wrap(function):
        @functools.wraps(function)
        def recording(*args, **options):
            try:
                return function(*args, **options)
            except BaseException as error:
                raised.append(error)
                raise
        return recording
    yield wrap
    if raised:
        raise raised[0]


class _HeldThreads:
    def __init__(self):
        self._go_on = threading.Event()
        self._go_on.set()
        self.started = []

    def hold(self):
        self._go_on.clear()

    def release(self):
        self._go_on.set()

    def wait(self):
        self._go_on.wait(60)


@pytest.fixture
def threads(monkeypatch):
    """After threads.hold(), every thread that is started waits before its first line, until
    threads.release() or the end of the test. So a test can do something between the answer to
    Start and the beginning of the step. All threads have ended when the test is over."""
    held, begin, run = _HeldThreads(), threading.Thread.start, threading.Thread.run

    def note_then_start(thread):
        held.started.append(thread)          # not in run(), which can begin after the test ended
        begin(thread)

    def wait_then_run(thread):
        held.wait()
        run(thread)
    monkeypatch.setattr(threading.Thread, 'start', note_then_start)
    monkeypatch.setattr(threading.Thread, 'run', wait_then_run)
    yield held
    held.release()
    for thread in held.started:              # it grows while the steps start their workers
        thread.join(60)
    assert not [thread for thread in held.started if thread.is_alive()]


@pytest.fixture
def cull(app):
    """Run Cull on a folder, the way the page does with its default settings."""
    def run(folder, strictness=1.0, adaptive=True, rescue=False):
        app.state['folder'] = str(folder)
        run_here('cull', folder, replace(app.state['settings'], strictness=strictness,
                                         adaptive=adaptive, rescue=rescue))
        assert app.state['cull']['outcome'] in ('finished', 'stopped')
        return {p['name']: p['tier'] for p in app.state['cull']['photos']}
    return run


@pytest.fixture
def dedup(app):
    """Run Dedup on a folder and return the names of the photos it keeps."""
    def run(folder, similarity=0.8, **settings):
        app.state['folder'] = str(folder)
        run_here('dedup', folder, replace(app.state['settings'], similarity=similarity,
                                          **settings))
        assert app.state['dedup']['outcome'] in ('finished', 'stopped')
        return [p.replace('\\', '/').rsplit('/', 1)[-1]
                for p in app.state['dedup']['kept_paths']]
    return run


@pytest.fixture
def rank(app):
    """Run Rank on a folder and return the names of the photos it scores."""
    def run(folder, model=None, **settings):
        app.state['folder'] = str(folder)
        run_here('rank', folder, replace(app.state['settings'], **settings), model)
        assert app.state['rank']['outcome'] in ('finished', 'stopped')
        return [s.filename for s in app.state['rank']['scores']]
    return run


@pytest.fixture
def finish(app):
    """Look for the improvements that the settings ask for in the TOP N of what `rank` ranked,
    with the fake models that these need: one that finds faces, and for crops one for bodies."""
    def run(*loaded):
        run_here('finish', session.ranked_folder(), dict(app.state['rank']),
                 [p['name'] for p in session.build_topn()], app.state['settings'], *loaded)
        assert app.state['finish']['outcome'] in ('finished', 'stopped')
        return app.state['finish']['status']
    return run


@pytest.fixture
def model(monkeypatch):
    """An installed model, that finds coloured squares. It counts how often it was used, also
    for only finding them."""
    model = ColourModel()
    monkeypatch.setattr(faces, 'CURRENT', entry(model))
    monkeypatch.setattr(faces, 'FINDER', finder_entry(model))
    monkeypatch.setattr(models, 'is_installed', lambda entry: True)
    monkeypatch.setattr(models, 'load', lambda entry: entry.load({}))
    return model


@pytest.fixture
def small_crops(monkeypatch):
    """For generated photos, which have far fewer pixels than real ones."""
    monkeypatch.setattr(crops, '_SMALLEST', 100)


@pytest.fixture
def body_model(model, small_crops, monkeypatch):
    """An installed model that finds bodies, next to the one that finds coloured squares."""
    body_model = BodyModel()
    monkeypatch.setattr(bodies, 'CURRENT', body_entry(body_model))
    return body_model


@pytest.fixture
def people(app):
    """Run People on a folder with a fake model. Returns the number of faces in
    each photo."""
    def run(folder, model=None):
        model = model or ColourModel()
        app.state['folder'] = str(folder)
        run_here('people', folder, app.state['settings'], faces.CURRENT, model)
        assert app.state['people']['outcome'] in ('finished', 'stopped')
        return {name: len(those) for name, (_, those) in app.state['people']['found'].items()}
    return run


@pytest.fixture
def export(app, client):
    """Export the ranked photos the way the page does, and wait for the result."""
    def run(output, profile='whatsapp-hd', topn=50, during=lambda: None, **more):
        response = client.post('/api/export', json={
            'profile': profile, 'output': str(output), 'topn': topn, **more})
        assert response.json == {'ok': True}
        during()
        return wait_for_export(client)
    return run
