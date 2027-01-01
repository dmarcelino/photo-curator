"""Every photo is measured once, and again only when it has to be."""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from helpers import RAW_SAMPLE, blurred, raw_photo, save, scene, the_entry

from curator import images, measure
from curator.pipeline import Settings, run
from curator.store import Photo, open_store
from curator.workers import Stopped

ROOT = Path(__file__).resolve().parent.parent


def ignore(*progress):
    pass


def process(folder, settings=Settings(), watch=ignore):
    with open_store() as store:
        return run(store, str(folder), settings, watch)


def outcome(result):
    """Everything in a Result, as text that can be compared."""
    return json.dumps([[vars(d) for d in result.decisions], result.tiers, result.groups,
                       {name: vars(s) for name, s in result.scores.items()}])


@pytest.fixture(scope='module')
def samples(tmp_path_factory):
    """Photos that need every step: b.jpg and b2.jpg are only similar enough for
    ORB features to decide."""
    folder = tmp_path_factory.mktemp('samples')
    wide = scene(1, (1000, 700))
    save(folder / 'a.jpg', scene(2))
    save(folder / 'b.jpg', wide.crop((0, 0, 800, 600)))
    save(folder / 'b2.jpg', wide.crop((40, 20, 840, 620)))
    save(folder / 'blurry.jpg', blurred(scene(3)))
    save(folder / 'phone.heic', scene(4))
    raw_photo(folder / 'raw.rw2')
    return folder


@pytest.fixture
def folder(samples, tmp_path):
    return Path(shutil.copytree(samples, tmp_path / 'photos'))


@pytest.fixture
def steps(monkeypatch):
    """The steps that really measured a photo, as {(step, name)}."""
    done = set()

    def wrap(step, function):
        def wrapper(path):
            done.add((step, path.name))
            return function(path)
        return wrapper
    for step, function in list(measure._STEPS.items()):
        monkeypatch.setitem(measure._STEPS, step, wrap(step, function))
    return done


@pytest.fixture
def no_decoding(monkeypatch):
    def arrange():
        def refuse(path, *_):
            raise AssertionError(f'{path} was decoded')
        for reader in ('imread_bgr', 'imread_gray', 'open_image_pil'):
            monkeypatch.setattr(images, reader, refuse)
    return arrange


NAMES = {'a.jpg', 'b.jpg', 'b2.jpg', 'blurry.jpg', 'phone.heic', 'raw.rw2'}


# --------------------------------------------------------------------------- reuse

def test_a_second_run_decodes_nothing(folder, steps, no_decoding):
    first = process(folder)
    assert {(step, name) for step in ('cull', 'dedup', 'rank') for name in NAMES} <= steps
    assert {('orb', 'b.jpg'), ('orb', 'b2.jpg')} <= steps
    assert set(first.scores) == NAMES
    steps.clear()
    no_decoding()
    assert outcome(process(folder)) == outcome(first)
    assert steps == set()


def test_the_page_decodes_nothing_the_second_time(folder, cull, dedup, rank, no_decoding):
    first = cull(folder), dedup(folder), rank(folder)
    no_decoding()
    assert (cull(folder), dedup(folder), rank(folder)) == first


def test_other_settings_decode_nothing(folder, no_decoding):
    process(folder)
    no_decoding()
    strict = process(folder, Settings(strictness=1.6))
    assert strict.tiers != process(folder, Settings(strictness=0.6)).tiers
    weights = dict(aesthetic=0, composition=0, technical=0, sharpness=50, color=0)
    best = process(folder, Settings(weights=weights, top=1)).selected()
    assert [d.name for d in best] == ['raw.rw2']


@pytest.mark.parametrize('step', ['cull', 'dedup', 'orb', 'rank'])
def test_a_new_version_repeats_only_its_step(folder, steps, monkeypatch, step):
    first = process(folder)
    of_step = {done for done in steps if done[0] == step}
    steps.clear()
    monkeypatch.setitem(measure.VERSIONS, step, measure.VERSIONS[step] + 1)
    assert outcome(process(folder)) == outcome(first)
    assert steps == of_step and steps
    steps.clear()
    process(folder)
    assert steps == set()


def test_only_an_edited_photo_is_measured_again(folder, steps):
    process(folder)
    steps.clear()
    save(folder / 'a.jpg', scene(8))
    (folder / 'raw.rw2').rename(folder / 'renamed.rw2')
    save(folder / 'new.jpg', scene(9))
    result = process(folder)
    assert steps == {(step, name) for step in ('cull', 'dedup', 'rank')
                     for name in ('a.jpg', 'new.jpg')}
    assert 'renamed.rw2' in result.scores


def test_a_moved_folder_is_not_measured_again(folder, no_decoding):
    first = process(folder)
    no_decoding()
    moved = process(folder.rename(folder.with_name('moved')))
    assert [vars(d) for d in moved.decisions] == [vars(d) for d in first.decisions]


# ---------------------------------------------------------------------- unreadable

def test_an_unreadable_photo_is_tried_again(folder, steps):
    (folder / 'a.jpg').write_bytes(b'not a photo')
    for _ in range(2):
        steps.clear()
        result = process(folder)
        (decision,) = [d for d in result.decisions if d.name == 'a.jpg']
        assert (decision.reason, decision.detail) == ('unreadable', measure.UNREADABLE)
        assert set(result.scores) == NAMES - {'a.jpg'}
    assert steps == {('cull', 'a.jpg')}
    save(folder / 'a.jpg', scene(2))
    assert set(process(folder).scores) == NAMES


def test_a_step_that_fails_does_not_end_the_run(folder, monkeypatch):
    def fail(path):
        raise ValueError('an odd photo')
    monkeypatch.setitem(measure._STEPS, 'rank', fail)
    result = process(folder)
    assert {d.reason for d in result.decisions} == {'unreadable'}


def test_the_log_says_where_a_step_failed(folder, monkeypatch, caplog):
    """A defect in the app looks like a damaged photo to the user, so it has to be found there."""
    def defect(path):
        return {}['no such key']
    monkeypatch.setitem(measure._STEPS, 'cull', defect)
    with open_store() as store:
        photo, *_ = store.photos(folder, [folder / 'a.jpg'])
        with pytest.raises(measure.PhotoProblem, match=re.escape(measure.UNREADABLE)):
            measure.measure(store, photo, 'cull')
    entry = the_entry(caplog, 'curator.measure')
    assert entry.getMessage() == f"could not measure {folder / 'a.jpg'}: 'no such key'"
    assert entry.levelname == 'WARNING' and entry.exc_info[0] is KeyError
    assert 'in defect' in caplog.text


def test_a_cut_off_jpeg_is_still_used(folder, steps):
    """OpenCV reads what is there. Without a signature it has no duplicates."""
    data = (folder / 'a.jpg').read_bytes()
    (folder / 'a.jpg').write_bytes(data[:len(data) * 3 // 4])
    result = process(folder)
    assert 'a.jpg' in result.scores and result.groups['a.jpg'] == 'a.jpg'
    steps.clear()
    process(folder)
    assert steps == {('dedup', 'a.jpg')}


# ---------------------------------------------------------- changes while measuring

@pytest.mark.parametrize('step, reader', [
    ('cull', 'imread_bgr'), ('dedup', 'imread_gray'), ('orb', 'imread_gray'), ('rank', 'imread_bgr')])
def test_nothing_is_saved_for_a_photo_that_changes(folder, monkeypatch, step, reader):
    path, read = folder / 'a.jpg', getattr(images, reader)
    replacement = save(folder.parent / 'other.jpg', scene(8))

    def replace_then_read(p):
        os.replace(replacement, path)
        return read(p)
    info = path.stat()
    with open_store() as store:
        photo = Photo(path, info.st_size, info.st_mtime_ns)
        with monkeypatch.context() as patch:
            patch.setattr(images, reader, replace_then_read)
            with pytest.raises(measure.PhotoProblem, match='changed'):
                measure.measure(store, photo, step)
        with pytest.raises(measure.PhotoProblem, match='changed'):
            measure.measure(store, photo, step)      # it is still not the photo in the list
        assert store._query('SELECT * FROM measurement') == store._query('SELECT * FROM photo') == []


def test_the_page_reports_a_photo_that_changes(folder, cull, client, monkeypatch):
    path, read = folder / 'a.jpg', images.imread_bgr
    replacement = save(folder.parent / 'other.jpg', scene(8))

    def replace_then_read(p):
        if p == str(path) and replacement.exists():
            os.replace(replacement, path)
        return read(p)
    monkeypatch.setattr(images, 'imread_bgr', replace_then_read)
    assert 'a.jpg' not in cull(folder)
    assert 'because it changed: 1 file: a.jpg' in client.get('/api/progress/cull').json['status']
    assert 'a.jpg' in cull(folder)


# -------------------------------------------------------------------- interruptions

def test_a_stopped_run_continues(folder, steps, one_at_a_time):
    def stop_at_the_third(step, done, total, photo):
        if done == 3:
            raise Stopped
    with pytest.raises(Stopped):
        process(folder, watch=stop_at_the_third)
    first = set(steps)
    assert len(first) == 3
    steps.clear()
    process(folder)
    assert {s for s in steps if s[0] == 'cull'} == {('cull', name) for name in NAMES} - first


_RUN = '''
import json, os, sys
from curator import images, pipeline, workers
from curator.pipeline import Settings, run
from curator.store import open_store
if sys.argv[2]:
    workers.photos_at_once = lambda: 1
read = images.imread_bgr
def read_or_die(path, *options):
    if sys.argv[2] and path.endswith(sys.argv[2]):
        os._exit(9)
    return read(path, *options)
images.imread_bgr = read_or_die
with open_store() as store:
    result = run(store, sys.argv[1], Settings(), lambda *progress: None)
print(json.dumps([[vars(d) for d in result.decisions], result.tiers, result.groups,
                  {name: vars(s) for name, s in result.scores.items()}]))
'''


def start(folder, data, die_at=''):
    return subprocess.Popen([sys.executable, '-c', _RUN, str(folder), die_at], cwd=ROOT,
                            env=dict(os.environ, PHOTOCURATOR_DATA=str(data)),
                            stdout=subprocess.PIPE, text=True)


def test_a_killed_run_continues(folder, steps):
    process_ = start(folder, os.environ['PHOTOCURATOR_DATA'], die_at='blurry.jpg')
    process_.communicate(timeout=60)
    assert process_.returncode == 9
    process(folder)
    assert {name for step, name in steps if step == 'cull'} == {'blurry.jpg', 'phone.heic', 'raw.rw2'}


def test_two_programs_at_once(folder, tmp_path):
    for seed in range(20, 30):
        save(folder / f'{seed}.jpg', scene(seed))
    both = [start(folder, tmp_path / 'shared') for _ in range(2)]
    alone = start(folder, tmp_path / 'alone')
    results = [p.communicate(timeout=100)[0] for p in (alone, *both)]
    assert [p.returncode for p in (alone, *both)] == [0, 0, 0]
    assert results[0] == results[1] == results[2] and len(json.loads(results[0])[0]) == 16


# -------------------------------------------------------------------- fixed values

RECORDED = {
    ('cull', 'png'): {'sharpness': 539.90056, 'quality': 53.762974},
    ('cull', 'rw2'): {'sharpness': 3097.4069, 'quality': 77.807793},
    ('dedup', 'png'): {'signature': 'cff9f313071538081943426e6ee5d1d03072070f45f8080a',
                       'sharpness': 105.67871, 'date': None},
    ('dedup', 'rw2'): {'signature': '3f07010141c1f000ff5f7bbb87074363000000e0f0b8b800',
                       'sharpness': 724.91932, 'date': '2023:11:18 09:49:12'},
    ('orb', 'png'): {'count': 299, 'descriptors': [
        0.5015, 0.5398, 0.4921, 0.4984, 0.5157, 0.5046, 0.5231, 0.4703]},
    ('orb', 'rw2'): {'count': 300, 'descriptors': [
        0.5223, 0.5398, 0.5136, 0.5117, 0.5345, 0.5277, 0.524, 0.5052]},
    ('rank', 'png'): {
        'composition': 73.163717, 'technical': 96.005807, 'sharpness': 17.623466,
        'color': 65.598905, 'aesthetic': 66.523749, 'dynamic_range': 91.363636,
        'rule_of_thirds': 78.519444, 'horizon_level': 60.0, 'balance': 75.615979,
        'exposure': 100.0, 'tonal': 100.0, 'white_balance': 88.289373, 'noise': 95.698412,
        'colorfulness': 100.0, 'harmony': 13.997262},
    ('rank', 'rw2'): {
        'composition': 32.536948, 'technical': 80.113863, 'sharpness': 100.0,
        'color': 47.974519, 'aesthetic': 65.187989, 'dynamic_range': 80.454545,
        'rule_of_thirds': 25.703962, 'horizon_level': 0.0, 'balance': 78.739868,
        'exposure': 99.998192, 'tonal': 100.0, 'white_balance': 35.936881, 'noise': 37.441343,
        'colorfulness': 40.938261, 'harmony': 58.528906},
}


@pytest.mark.parametrize('step, kind', RECORDED)
def test_the_measured_values(tmp_path, step, kind):
    path = RAW_SAMPLE if kind == 'rw2' else save(tmp_path / 'photo.png', scene(1))
    values, complete = measure._STEPS[step](path)
    if step == 'orb':
        # Their order differs between processors, so: how many bits are set, in 8 parts.
        bits = np.unpackbits(measure.features_of(values)[1], axis=1)
        values['descriptors'] = bits.reshape(len(bits), 8, 32).mean(axis=(0, 2)).tolist()
    expected = RECORDED[step, kind]
    same = values.keys() == expected.keys() and all(
        values[name] == (value if isinstance(value, (str, type(None))) else pytest.approx(value, rel=1e-4))
        for name, value in expected.items())
    assert complete and same, (
        f'The step `{step}` measures something else than before: {values}. If that is on purpose, '
        f"raise VERSIONS['{step}'] in curator/measure.py, or the app mixes old and new values. "
        'Then record the new values here.')
