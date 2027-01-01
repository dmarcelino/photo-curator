"""Several photos are measured at the same time, with the same result as one at a time."""

import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest
from fake_faces import face_photo
from helpers import blurred, raw_photo, save, scene, snapshot
from step_helpers import run_here

from curator import cli, images, measure, pipeline, workers
from curator.paths import data_folder
from curator.pipeline import Analysis, Settings, run
from curator.store import FILE_NAME, Store, StoreError, open_store
from curator.workers import Stopped, photos_at_once

ROOT = Path(__file__).resolve().parent.parent


def ignore(*progress):
    pass


@pytest.fixture
def at_once(monkeypatch):
    def arrange(count):
        monkeypatch.setattr(workers, 'photos_at_once', lambda: count)
    return arrange


@pytest.fixture
def small(tmp_path):
    """40 small and sharp photos."""
    folder = tmp_path / 'photos'
    for i in range(40):
        save(folder / f'{i:02}.jpg', scene(i, (400, 300)))
    return folder


def saved_steps(step):
    """The names of the photos that have a saved measurement of the step."""
    db = sqlite3.connect(data_folder() / FILE_NAME)
    try:
        return {name for name, in db.execute(
            'SELECT name FROM photo JOIN measurement USING (identity) WHERE step = ?', (step,))}
    finally:
        db.close()


# ----------------------------------------------------------------------- how many

@pytest.mark.parametrize('cores, expected', [
    (None, 1), (1, 1), (2, 1), (3, 1), (4, 2), (8, 4), (10, 5), (16, 8), (64, 8)])
def test_how_many(monkeypatch, cores, expected):
    monkeypatch.setattr(os, 'cpu_count', lambda: cores)
    assert photos_at_once() == expected


class Pool(workers.ThreadPoolExecutor):
    """Counts the photos that were handed to the workers."""
    taken_on = 0

    def submit(self, *args):
        type(self).taken_on += 1
        return super().submit(*args)


@pytest.mark.parametrize('count, most', [(1, 1), (2, 4), (8, 16)])
def test_no_more_photos_are_taken_on_than_allowed(small, monkeypatch, count, most):
    monkeypatch.setattr(workers, 'ThreadPoolExecutor', Pool)
    monkeypatch.setattr(Pool, 'taken_on', 0)
    lock, running, highest, ahead, used = threading.Lock(), [], [], [], []

    def work(name):
        with lock:
            running.append(name)
            highest.append(len(running))
        time.sleep(0.002)
        with lock:
            running.remove(name)

    def use(name, result):
        ahead.append(Pool.taken_on - len(used))
        used.append(name)
    with open_store() as store:
        analysis = Analysis(store, small, Settings(), count)
        analysis._for_each(analysis.photos, work, use, ignore)
    assert used == sorted(p.name for p in small.iterdir()) and Pool.taken_on == 40
    assert max(ahead) == most and max(highest) <= count


# ---------------------------------------------------------------- in their order

@pytest.mark.parametrize('step', ['cull', 'dedup', 'rank'])
def test_a_later_photo_is_ready_first(small, monkeypatch, in_worker, step):
    """The first photo is only ready after all others that were taken on with it."""
    function, done, others_done = measure._STEPS[step], [], threading.Event()

    @in_worker
    def first_is_last(path):
        if path.name == '00.jpg':
            assert others_done.wait(30)
        values = function(path)
        done.append(path.name)
        if len(done) == 7:
            others_done.set()
        return values
    monkeypatch.setitem(measure._STEPS, step, first_is_last)
    shown, scores = [], []
    with open_store() as store:
        analysis = Analysis(store, small, Settings(), 4)
        names = list(analysis.photos)

        def watch(number, total, photo):
            shown.append((number, total, photo.name))
        {'cull': lambda: analysis.cull(watch),
         'dedup': lambda: analysis.dedup(names, watch),
         'rank': lambda: analysis.rank(names, scores, watch)}[step]()
    assert done.index('00.jpg') == 7
    assert shown == [(i, 40, name) for i, name in enumerate(names)]
    used = {'cull': list(analysis.culled), 'rank': [s.filename for s in scores],
            'dedup': list(analysis.groups.group_of) if analysis.groups else None}[step]
    assert used == names == sorted(names)


# -------------------------------------------------------------- when a step ends

@pytest.fixture
def no_worker_left():
    before = set(threading.enumerate())
    yield
    assert set(threading.enumerate()) <= before


def test_stop_finishes_and_saves_what_is_in_progress(small, monkeypatch, no_worker_left):
    function, started = measure._STEPS['cull'], []

    def slowly(path):
        started.append(path.name)
        time.sleep(0.02)
        return function(path)
    monkeypatch.setitem(measure._STEPS, 'cull', slowly)

    def stop(done, total, photo):
        if done == 10:
            raise Stopped
    before = snapshot(small)
    with open_store() as store:
        analysis = Analysis(store, small, Settings(), 4)
        with pytest.raises(Stopped):
            analysis.cull(stop)
        assert not [t for t in threading.enumerate() if t.name.startswith('ThreadPool')]
        # Those that were used count, and a few more can be saved.
        assert len(analysis.culled) == 10 and 10 <= len(started) <= 10 + 8
        assert saved_steps('cull') == set(started)
        first = set(started)
        started.clear()
        Analysis(store, small, Settings(), 4).cull(ignore)
    assert not first & set(started) and len(first) + len(started) == 40
    assert snapshot(small) == before


def test_an_error_in_a_step(small, no_worker_left):
    def fail(name, result):
        if name == '05.jpg':
            raise ValueError('an error in the step')
    with open_store() as store:
        analysis = Analysis(store, small, Settings(), 4)
        with pytest.raises(ValueError, match='an error in the step'):
            analysis._for_each(analysis.photos, lambda name: time.sleep(0.005), fail, ignore)


def test_no_thread_for_a_worker(small, monkeypatch, no_worker_left):
    """Only a refusal because the app is being closed counts as Stop."""
    class Refuses(workers.ThreadPoolExecutor):
        def submit(self, work, name):
            if name == '09.jpg':
                raise RuntimeError("can't start new thread")
            return super().submit(work, name)
    monkeypatch.setattr(workers, 'ThreadPoolExecutor', Refuses)
    with open_store() as store:
        with pytest.raises(RuntimeError, match='new thread'):
            Analysis(store, small, Settings(), 4).cull(ignore)


def test_no_photo_is_started_after_a_failure(small, no_worker_left):
    started, failing = [], threading.Event()

    def work(name):
        started.append(name)
        if name == '03.jpg':
            failing.set()
            raise StoreError('the disk is full')
        assert failing.wait(30)              # its thread can begin late
        time.sleep(0.3)                      # so that the failure comes first
    with open_store() as store:
        analysis = Analysis(store, small, Settings(), 4)
        with pytest.raises(StoreError, match='the disk is full'):
            analysis._for_each(analysis.photos, work, ignore, ignore)
    assert sorted(started) == ['00.jpg', '01.jpg', '02.jpg', '03.jpg']


def test_another_program_keeps_the_saved_data_locked(small, monkeypatch, no_worker_left):
    """The workers don't wait for it one after the other."""
    monkeypatch.setattr('curator.store._WAIT', 1)
    with open_store() as store:
        analysis = Analysis(store, small, Settings(), 8)
        other = sqlite3.connect(data_folder() / FILE_NAME, isolation_level=None)
        try:
            other.execute('BEGIN IMMEDIATE')
            start = time.monotonic()
            with pytest.raises(StoreError, match='another program is using it'):
                analysis.cull(ignore)
            took = time.monotonic() - start
        finally:
            other.close()
        assert took < 4           # 8 workers, and before that up to 16 photos
        analysis.cull(ignore)     # the same connection works again
    assert len(saved_steps('cull')) == 40


@pytest.mark.parametrize('count', [1, 8])
def test_a_failure_to_save(small, cull, app, monkeypatch, at_once, no_worker_left, count):
    """The step ends with the message for the first photo that can't be saved."""
    save_measurement = Store.save_measurement

    def fail(self, photo, step, version, values):
        if photo.name >= '05.jpg':
            raise StoreError(f'the disk is full at {photo.name}')
        save_measurement(self, photo, step, version, values)
    monkeypatch.setattr(Store, 'save_measurement', fail)
    at_once(count)
    run_here('cull', small, replace(app.state['settings'], rescue=False))
    assert app.state['cull']['status'] == 'Error: the disk is full at 05.jpg'
    assert not app.state['cull']['running']
    assert saved_steps('cull') == {f'0{i}.jpg' for i in range(5)}


def test_all_formats_are_loaded_before_the_first_photo():
    """Pillow can't do that safely while several threads open photos."""
    code = 'from curator import images; from PIL import Image; print(Image.init())'
    result = subprocess.run([sys.executable, '-c', code], cwd=ROOT, capture_output=True, text=True)
    assert result.stdout.split() == ['False'], result.stderr      # False: nothing left to load


# ---------------------------------------------------------------- the same result

@pytest.fixture(scope='module')
def samples(tmp_path_factory):
    """Every kind of photo. b.jpg and b2.jpg are only similar enough for ORB features to
    decide, `gone` is deleted during the run, and the last ones are left out."""
    folder = tmp_path_factory.mktemp('samples')
    wide = scene(1, (1000, 700))
    save(folder / 'a.jpg', scene(2, (3000, 2000)))               # slower than the next ones
    save(folder / 'b.jpg', wide.crop((0, 0, 800, 600)))
    save(folder / 'b2.jpg', wide.crop((40, 20, 840, 620)))
    save(folder / 'blurry.jpg', blurred(scene(3)))
    save(folder / 'blurry b.jpg', blurred(wide.crop((0, 0, 800, 600)), 5))
    (folder / 'damaged.jpg').write_bytes(b'not a photo')
    face_photo(folder / 'faces1.png', 'red', 'green', seed=5)
    face_photo(folder / 'faces2.png', 'red', 'blue', seed=6, blurred=['blue'])
    face_photo(folder / 'faces2 again.png', 'red', 'blue', seed=6)
    face_photo(folder / 'faces3.jpg', 'yellow', seed=7, taken='2024:06:01 12:00:00')
    face_photo(folder / 'faces4.jpg', 'yellow', seed=7, taken='2024:06:01 12:00:01')
    save(folder / 'gone.jpg', scene(8))
    for i in range(3):
        save(folder / f'phone{i}.heic', scene(10 + i))
        raw_photo(folder / f'raw{i}.rw2')
    save(folder / 'z blurry.jpg', blurred(scene(9)))
    return folder


def everything(samples, place, monkeypatch, model, count):
    """All that a run finds out and saves, as text, so that the order counts too."""
    folder = Path(shutil.copytree(samples, place / 'photos'))
    monkeypatch.setenv('PHOTOCURATOR_DATA', str(place / 'data'))
    monkeypatch.setattr(workers, 'photos_at_once', lambda: count)
    progress = []

    def watch(step, done, total, photo):
        if not progress:
            (folder / 'gone.jpg').unlink()
        progress.append((step, done, total, photo.name))
    with open_store() as store:
        result = run(store, folder, Settings(top=6, people_coverage=True), watch, model)
        rows = store._query('SELECT identity, step, version, "values" FROM measurement '
                            'ORDER BY identity, step')
        photos = store._query('SELECT name, identity FROM photo ORDER BY name')

        # The steps on their own, as on the page, for the lists that a Result doesn't have.
        analysis, scores, others, found, sharpness = Analysis(store, folder, Settings()), [], [], {}, {}
        names = list(analysis.photos)
        analysis.cull(ignore)
        analysis.dedup(names[::2], ignore)
        analysis.rank(names[::2], scores, ignore)
        analysis.rank_others(names[1::2], others, ignore)
        analysis.people(pipeline.faces.CURRENT, model, found, ignore)
        analysis.face_sharpness(pipeline.faces.CURRENT, found, sharpness, ignore)
    return result, json.dumps({
        'decisions': [vars(d) for d in result.decisions], 'tiers': result.tiers,
        'groups': result.groups, 'no faces': result.no_faces,
        'scores': [{**vars(s), 'path': name} for name, s in result.scores.items()],
        'coverage': repr(result.coverage), 'progress': progress, 'photos': photos, 'saved': rows,
        'steps': [analysis.culled, analysis.problems, sharpness,
                  [vars(c) for c in analysis.groups.clusters],
                  [s.filename for s in scores], [s.filename for s in others],
                  {name: [f.vector.tobytes().hex() for f in those]
                   for name, those in found.items()}]}, indent=1)


def test_the_result_is_the_same(samples, tmp_path, monkeypatch, model):
    result, alone = everything(samples, tmp_path / 'one', monkeypatch, model, 1)
    _, together = everything(samples, tmp_path / 'eight', monkeypatch, model, 8)
    assert together == alone

    # The folder has what it is meant to have.
    reasons = {d.name: d.reason for d in result.decisions}
    details = {d.name: d.detail for d in result.decisions}
    assert details['damaged.jpg'] == measure.UNREADABLE and details['gone.jpg'] == measure.GONE
    assert Counter(result.tiers.values())['blurry'] >= 2 and 'similar' in reasons.values()
    assert result.coverage.people >= 4
    assert {step for _, step, *_ in json.loads(alone)['saved']} == {
        'cull', 'dedup', 'orb', 'rank', 'faces:colours', 'faces:colours:sharpness'}


def test_photos_that_are_left_out(samples, tmp_path, at_once):
    """They have the same groups and scores as one at a time, and come after the photos
    that can be selected."""
    folder, seen = Path(shutil.copytree(samples, tmp_path / 'photos')), []
    for count in (1, 8):
        at_once(count)
        steps = []
        with open_store() as store:
            store.delete_measurements('')
            result = run(store, folder, Settings(), lambda step, *_: steps.append(step))
        assert steps == sorted(steps, key=['cull', 'dedup', 'rank', 'others'].index)
        left_out = [d.name for d in result.decisions if not d.rank]
        seen.append([(name, result.groups.get(name), vars(result.scores[name]))
                     for name in left_out if name in result.scores])
    assert seen[0] == seen[1] and len(seen[0]) >= 4


# ------------------------------------------------- Stop, a kill and Ctrl-C while busy

def test_stop_on_the_page(small, cull, app, monkeypatch, at_once):
    at_once(8)
    read, decoded = images.imread_bgr, []

    def slowly(path, *options):
        decoded.append(Path(path).name)
        if len(decoded) == 12 and not stopped:
            stopped.append(True)
            app.state['cull']['cancel'] = True
        time.sleep(0.01)
        return read(path, *options)
    monkeypatch.setattr(images, 'imread_bgr', slowly)
    before, stopped = snapshot(small), []
    shown = cull(small)
    assert app.state['cull']['status'].startswith(f'Stopped at {len(shown)}/40')
    first = set(decoded)
    assert set(shown) <= first == saved_steps('cull') and len(first) <= len(shown) + 16
    decoded.clear()
    assert len(cull(small)) == 40
    assert not first & set(decoded) and len(first) + len(decoded) == 40
    assert snapshot(small) == before


# Slow photos, eight at a time, and what happens when the given one is measured.
_BUSY = '''
import os, sys, threading, time
from curator import cli, images, pipeline, workers
workers.photos_at_once = lambda: 8
read, lock, calls = images.imread_bgr, threading.Lock(), []

def wrapper(path, *options):
    with lock:
        calls.append(path)
        if len(calls) == 20:
            happens()
    time.sleep(0.05)
    return read(path, *options)
images.imread_bgr = wrapper
'''

_KILLED = _BUSY + '''
def happens():
    os._exit(9)
sys.exit(cli.main(['run', sys.argv[1]]))
'''

# As if the user pressed it: on every system, and only for this program.
_CTRL_C = _BUSY + '''
import signal
def happens():
    signal.raise_signal(signal.SIGINT)
sys.exit(cli.main(['run', sys.argv[1]]))
'''

_CLOSED = _BUSY + '''
import signal, socket
from web.app import PORT, app
signal.signal(signal.SIGINT, signal.default_int_handler)      # as in a terminal
def happens():
    signal.raise_signal(signal.SIGINT)
def cull():
    client = app.test_client()
    client.environ_base['HTTP_HOST'] = f'127.0.0.1:{PORT}'
    while True:                       # until the server answers
        try:
            socket.create_connection(('127.0.0.1', PORT), 1).close()
            break
        except OSError:
            time.sleep(0.05)
    assert client.post('/api/run/cull', json={'folder': sys.argv[1]}).json == {'ok': True}
threading.Thread(target=cull, daemon=True).start()
try:
    app.run(host='127.0.0.1', port=PORT, threaded=True)
finally:
    print('closed', len(calls), flush=True)
'''


# The step is certain to go on after the program has ended.
_ENDED = '''
import sys, threading, time
from curator.pipeline import Analysis, Settings
from curator.store import open_store
busy = threading.Event()

def work(name):
    busy.set()
    time.sleep(0.05)

def step():
    with open_store() as store:
        analysis = Analysis(store, sys.argv[1], Settings(), 4)
        try:
            analysis._for_each(analysis.photos, work, lambda *_: None, lambda *_: None)
        except BaseException as e:
            print(type(e).__name__)
threading.Thread(target=step).start()
busy.wait()
'''


def busy(script, folder, **env):
    return subprocess.run([sys.executable, '-c', script, str(folder)], cwd=ROOT, timeout=60,
                          env=dict(os.environ, **env), capture_output=True, encoding='utf-8')


def go_on(folder, monkeypatch):
    """Finish the run, and return the names of the photos that Cull decoded."""
    decoded, function = [], measure._STEPS['cull']
    monkeypatch.setitem(measure._STEPS, 'cull',
                        lambda path: decoded.append(path.name) or function(path))
    assert cli.main(['run', str(folder)]) == 0
    return sorted(decoded)


def not_in(saved, folder):
    return sorted({p.name for p in folder.iterdir()} - saved)


def test_a_kill(small, monkeypatch):
    before = snapshot(small)
    assert busy(_KILLED, small).returncode == 9
    saved = saved_steps('cull')
    assert 0 < len(saved) < 20
    assert go_on(small, monkeypatch) == not_in(saved, small) and snapshot(small) == before


def test_ctrl_c(small, monkeypatch):
    before = snapshot(small)
    result = busy(_CTRL_C, small)
    assert result.returncode == 130 and cli.CONTINUES in result.stderr
    assert 'Traceback' not in result.stderr
    saved = saved_steps('cull')
    assert 20 <= len(saved) <= 20 + 16
    assert go_on(small, monkeypatch) == not_in(saved, small) and snapshot(small) == before


def test_python_ends_during_a_step(small):
    """It then refuses more photos, which isn't an error but a stop."""
    result = busy(_ENDED, small)
    assert (result.stdout.split(), result.stderr) == (['Stopped'], '')


def test_closing_the_app(small, tmp_path):
    """It ends after the photos that it has taken on, and not after the whole folder."""
    content = (small / '00.jpg').read_bytes()
    for i in range(400):
        (small / f'more{i:03}.jpg').write_bytes(content + str(i).encode())      # all different
    before = snapshot(small)
    with socket.socket() as free:
        free.bind(('127.0.0.1', 0))
        port = str(free.getsockname()[1])
    result = busy(_CLOSED, small, PHOTOCURATOR_PORT=port, HOME=str(tmp_path),
                  USERPROFILE=str(tmp_path))
    assert 'Traceback' not in result.stderr and 'Error' not in result.stderr
    (closed,) = [line.split() for line in result.stdout.splitlines() if line.startswith('closed')]
    # The server only notices Ctrl-C after up to half a second, so more can be decoded by then.
    assert result.returncode == 0 and int(closed[1]) < 300
    assert len(saved_steps('cull')) <= int(closed[1]) + 16
    assert snapshot(small) == before
