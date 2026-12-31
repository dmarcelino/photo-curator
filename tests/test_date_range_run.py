"""A range of dates in the three steps and on the command line."""

import errno
import json
import logging
import re
import shutil

import pytest
from fake_faces import face_photo
from helpers import blurred, raw_photo, save, scene

from curator import cli, dates, decide, faces, images, measure
from curator.paths import data_folder
from curator.pipeline import Analysis, Settings, run
from curator.store import open_store

DINNER = {'start': '2024-06-01T19:00', 'end': '2024-06-01T22:47'}


def ignore(*progress):
    pass


def process(folder, watch=ignore, model=None, **settings):
    with open_store() as store:
        return run(store, str(folder), Settings(**settings), watch, model)


def at(time):
    return f'2024:06:01 {time}'


@pytest.fixture(scope='module')
def samples(tmp_path_factory):
    """A lunch and a dinner. The photos of the lunch would change each result of the dinner:
    the limits of Cull, the groups of Dedup and the TOP N."""
    folder = tmp_path_factory.mktemp('samples')
    save(folder / 'lunch1.jpg', scene(1), taken=at('12:04:00'))
    save(folder / 'lunch2.jpg', scene(2), taken=at('13:00:00'))
    save(folder / 'lunch3.heic', scene(3), taken=at('15:10:00'))
    save(folder / 'dinner1.jpg', blurred(scene(1), 1), taken=at('19:02:00'))
    save(folder / 'dinner2.jpg', blurred(scene(5), 1.5), taken=at('20:00:00'))
    save(folder / 'dinner2 again.png', blurred(scene(5), 2), taken=at('20:00:01'))
    save(folder / 'dinner3.jpg', blurred(scene(6)), taken=at('21:00:00'))
    save(folder / 'dinner4.jpg', scene(7), taken=at('22:47:58'))
    save(folder / 'undated.jpg', scene(8))
    raw_photo(folder / 'camera.rw2')                      # of 2023
    return folder


@pytest.fixture
def folder(samples, tmp_path):
    return shutil.copytree(samples, tmp_path / 'photos')


@pytest.fixture
def measured(monkeypatch):
    """The names of the photos that a step really measures: {step: [names]}."""
    names = {step: [] for step in ('cull', 'dedup', 'rank')}
    for step, those in names.items():
        function = measure._STEPS[step]
        monkeypatch.setitem(measure._STEPS, step, lambda path, those=those, function=function: (
            those.append(path.name) or function(path)))
    return names


# ------------------------------------------------------------------------ the three steps

def test_the_same_result_as_in_a_folder_with_only_those_photos(folder, tmp_path):
    alone = tmp_path / 'alone'
    alone.mkdir()
    for path in folder.glob('dinner*'):
        shutil.copy2(path, alone)
    expected, result = process(alone), process(folder, **DINNER)
    assert result.tiers == expected.tiers and result.groups == expected.groups
    assert set(result.scores) == set(expected.scores) == {p.name for p in alone.iterdir()}
    assert [(s.filename, decide.weighted_overall(s, Settings().weights))
            for s in result.scores.values()] == [
        (s.filename, decide.weighted_overall(s, Settings().weights))
        for s in expected.scores.values()]
    inside = [d for d in result.decisions if d.reason != 'other date']
    assert inside == expected.decisions and result.selected() == expected.selected()
    # Else this would prove nothing.
    everything = process(folder)
    assert {n: everything.tiers[n] for n in expected.tiers} != expected.tiers
    assert everything.groups['dinner1.jpg'] == 'lunch1.jpg'


def test_only_photos_in_the_range_are_measured(folder, measured):
    process(folder, **DINNER)
    dinner = {p.name for p in folder.glob('dinner*')}
    assert {step: set(names) for step, names in measured.items()} == dict.fromkeys(measured, dinner)
    assert all(len(names) == len(dinner) for names in measured.values())


def test_a_wider_range_only_measures_the_added_photos(folder, measured):
    process(folder, **DINNER)
    for names in measured.values():
        names.clear()
    process(folder, start='2024-06-01T00:00', end='2024-06-01T23:59')
    added = {'lunch1.jpg', 'lunch2.jpg', 'lunch3.heic'}
    assert {step: set(names) for step, names in measured.items()} == dict.fromkeys(measured, added)


def test_what_is_saved_about_the_others_is_kept(folder):
    entry = faces.CURRENT
    with open_store() as store:
        photos = {p.name: p for p in Analysis(store, folder, Settings()).photos.values()}
        for name in ('lunch1.jpg', 'lunch2.jpg'):
            measure.measure(store, photos[name], 'cull')
        store.set_mark(folder / 'lunch1.jpg', 'blurry')
        store.set_crop(photos['lunch2.jpg'], (0.1, 0.1, 0.5, 0.5))
        store.set_ignored([(photos['lunch2.jpg'], 0)], entry.step, entry.version, True)
    process(folder, **DINNER)
    with open_store() as store:
        assert store.marks(folder) == {'lunch1.jpg': 'blurry'}
        assert store.crops(folder) == {'lunch2.jpg': (0.1, 0.1, 0.5, 0.5)}
        assert set(store.ignored_faces(folder, entry.step, entry.version)) == {'lunch2.jpg'}
    assert process(folder).tiers['lunch1.jpg'] == 'blurry'


def test_a_renamed_photo_outside_the_range_is_recognised(folder, measured):
    """A copy of it that is in the folder too must not get its mark."""
    process(folder)
    shutil.copy2(folder / 'lunch1.jpg', folder / 'lunch1 copy.jpg')
    with open_store() as store:
        store.set_mark(folder / 'lunch1.jpg', 'blurry')
        store.set_mark(folder / 'lunch2.jpg', 'soft')
    (folder / 'lunch2.jpg').rename(folder / 'renamed.jpg')
    for names in measured.values():
        names.clear()
    process(folder, **DINNER)
    with open_store() as store:
        assert store.marks(folder) == {'lunch1.jpg': 'blurry', 'renamed.jpg': 'soft'}
    assert process(folder).tiers['lunch1 copy.jpg'] != 'blurry' and measured['cull'] == []


def test_without_a_range_no_date_is_read(folder, monkeypatch):
    monkeypatch.setattr(dates, 'read', None)
    monkeypatch.setattr(dates, '_read', None)
    assert not any(d.reason == 'other date' for d in process(folder).decisions)


def test_reading_the_dates_comes_first(folder):
    steps = []
    process(folder, lambda step, *progress: steps.append(step), **DINNER)
    assert list(dict.fromkeys(steps)) == ['dates', 'cull', 'dedup', 'rank', 'others']
    assert steps.count('dates') == 10


def test_the_reasons(folder):
    decisions = {d.name: d for d in process(folder, **DINNER).decisions}
    assert list(decisions) == sorted(p.name for p in folder.iterdir())
    outside = {name: d.detail for name, d in decisions.items() if d.reason == 'other date'}
    assert outside == {'camera.rw2': '', 'lunch1.jpg': '', 'lunch2.jpg': '', 'lunch3.heic': '',
                       'undated.jpg': decide.WITHOUT_DATE}
    after = {d.name: d.reason for d in process(folder, end='2024-06-01T15:10').decisions}
    assert after['dinner1.jpg'] == 'other date' and after['camera.rw2'] != 'other date'
    assert 'other date' in decide.REASONS


# ---------------------------------------------------------------------- the command line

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


def inside(document):
    return {p['name'].split('.')[0] for p in document['photos'] if p['reason'] != 'other date'}


LUNCH_NAMES = {'lunch1', 'lunch2', 'lunch3'}
DINNER_NAMES = {'dinner1', 'dinner2', 'dinner2 again', 'dinner3', 'dinner4'}


@pytest.mark.parametrize('options, expected', [
    (['--from', '2024-06-01', '--to', '2024-06-01'], LUNCH_NAMES | DINNER_NAMES),
    (['--from', '2024-06-01 19:02'], DINNER_NAMES),
    (['--from', '2024-06-01T19:03'], DINNER_NAMES - {'dinner1'}),
    (['--to', '2024-06-01 15:10'], LUNCH_NAMES | {'camera'}),
    (['--to', '2024-05-31'], {'camera'}),
    # The last minute belongs to it.
    (['--from', '2024-06-01 22:00', '--to', '2024-06-01 22:47'], {'dinner4'}),
    (['--from', '2000-01-01'], LUNCH_NAMES | DINNER_NAMES | {'camera'}),
    ([], LUNCH_NAMES | DINNER_NAMES | {'camera', 'undated'})])
def test_the_options(folder, command, options, expected):
    code, document, _ = command(folder, *options)
    assert code == 0 and inside(document) == expected


def test_the_result_and_the_record(folder, command):
    code, document, err = command(folder, '--from', '2024-06-01 19:00', '--to', '2024-06-01 22:47')
    assert code == 0 and document['message'] in err
    assert '5 photos were outside the dates, 1 of them without a date.' in document['message']
    assert document['counts']['photos'] == 10 and document['counts']['other date'] == 5
    assert {k: document['settings'][k] for k in DINNER} == DINNER
    details = {p['name']: p['detail'] for p in document['photos'] if p['reason'] == 'other date'}
    assert details['undated.jpg'] == decide.WITHOUT_DATE and details['lunch1.jpg'] == ''
    with open_store() as saved:
        ((settings, decisions),) = saved._query('SELECT settings, decisions FROM run')
    assert {k: json.loads(settings)[k] for k in DINNER} == DINNER
    assert json.loads(decisions) == document['photos']
    assert 'outside' not in command(folder)[1]['message']


def test_photos_outside_the_dates_do_not_change_the_exit_code(folder, command):
    (folder / 'broken.jpg').write_bytes(b'not a photo')           # and so without a date
    assert command(folder)[0] == 3
    code, document, _ = command(folder, '--from', '2024-06-01')
    assert code == 0 and 'could not be read' not in document['message']


@pytest.fixture
def out_of_reach(monkeypatch):
    """Reading the date of dinner1.jpg fails, as on a bad memory card."""
    read = dates._read

    def failing(path):
        if path.name == 'dinner1.jpg':
            raise OSError(errno.EIO, 'Input/output error')
        return read(path)
    monkeypatch.setattr(dates, '_read', failing)


def test_a_photo_out_of_reach_is_unreadable_and_not_undated(folder, command, out_of_reach):
    code, document, _ = command(folder, '--from', '2024-06-01 19:00', '--to', '2024-06-01 22:47')
    assert code == 3 and '1 photo could not be read.' in document['message']
    assert '5 photos were outside the dates, 1 of them without a date.' in document['message']
    (photo,) = [p for p in document['photos'] if p['name'] == 'dinner1.jpg']
    assert (photo['reason'], photo['detail']) == ('unreadable', 'Input/output error')
    # Without a range, its date doesn't matter.
    assert command(folder)[0] == 0


@pytest.mark.parametrize('options, message', [
    (['--from', '2026-13-40'], '2026-13-40 is not a date such as 2026-06-01'),
    (['--to', 'yesterday'], 'yesterday is not a date'),
    (['--from', '2024-06-02', '--to', '2024-06-01'],
     'The start, 2024-06-02 00:00, is after the end, 2024-06-01 23:59.'),
    (['--from', '2024-06-01 18:01', '--to', '2024-06-01 18:00'], 'is after the end')])
def test_a_wrong_range_is_refused_first(folder, command, monkeypatch, options, message):
    monkeypatch.setattr(dates, '_read', None)
    code, document, err = command(folder, *options)
    assert (code, document) == (2, None) and message in re.sub(r'\s+', ' ', err)
    assert not data_folder().exists()


def test_nothing_in_the_range(folder, command, model, monkeypatch):
    monkeypatch.setattr(images, 'imread_bgr', None)
    monkeypatch.setattr(images, 'imread_gray', None)
    for options in ([], ['--people-coverage']):
        code, document, err = command(folder, '--from', '2025-01-01', *options)
        assert code == 1 and document['outcome'] == 'failed'
        assert 'No photo in this folder was taken in these dates' in err
        assert {p['reason'] for p in document['photos']} == {'other date'}


def test_people_coverage_only_covers_who_is_in_the_range(tmp_path, command, model):
    folder = tmp_path / 'photos'
    for name, who, time in (('lunch1', 'red', '12:00:00'), ('lunch2', 'blue', '12:10:00'),
                            ('dinner1', 'green', '19:00:00'), ('dinner2', 'red', '19:10:00')):
        face_photo(folder / f'{name}.png', who, seed=len(name) + ord(name[-1]) + ord(name[0]),
                   taken=at(time))
    code, document, _ = command(folder, '--people-coverage', '--to', '2024-06-01 15:00')
    assert code == 0 and inside(document) == {'lunch1', 'lunch2'} and model.calls == 2
    assert document['people'] == {'found': 2, 'covered': 2, 'not_covered': 0, 'ignored': 0}
    assert command(folder, '--people-coverage')[1]['people']['found'] == 3
