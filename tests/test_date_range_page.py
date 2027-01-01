"""The range of dates on the page: reading the dates for the slider, and which range each step
uses."""

import errno
import json
import re
import threading
import time
from types import SimpleNamespace

import pytest
from fake_faces import face_photo
from helpers import blurred, raw_photo, save, scene, snapshot, the_entry, wait_until
from page_helpers import names, start, wait_until_done

from curator import cli, dates, images
from curator.paths import data_folder
from web import session, steps

ALL = {'start': None, 'end': None}
LUNCH = {'start': None, 'end': '2024-06-01T15:10'}
DINNER = {'start': '2024-06-01T19:02', 'end': None}
STEPS = ('dedup', 'rank', 'people')


@pytest.fixture
def folder(tmp_path):
    """A lunch with red and green, and a dinner with red and blue."""
    folder = tmp_path / 'photos'
    for name, who, taken in (
            ('lunch1', ['red'], '12:04:00'), ('lunch2', ['red', 'green'], '14:00:00'),
            ('lunch3', ['green'], '15:10:58'), ('dinner1', ['red'], '19:02:00'),
            ('dinner2', ['blue'], '21:00:00'), ('dinner3', [], '22:47:00')):
        face_photo(folder / f'{name}.png', *who, seed=sum(map(ord, name)),
                   taken=f'2024:06:01 {taken}')
    face_photo(folder / 'undated.png', 'yellow', seed=1)
    return folder


def god_mode(client, folder, chosen, **options):
    """Like the page, which sends the range with each step."""
    start(client, 'cull', folder, strictness=1.0, **chosen)
    start(client, 'dedup', folder, similarity=0.8, **chosen)
    return start(client, 'rank', folder, **chosen, **options)


def in_folder(folder, *beginnings):
    return {p.name for p in folder.iterdir() if p.name.startswith(beginnings)}


def read_dates(client, folder):
    """Read the dates like the page does, and wait for the end."""
    assert client.post('/api/dates', json={'folder': str(folder)}).json == {'ok': True}
    return wait_until_done(client, 'dates')


def ranges(client, folder):
    return client.get('/api/ranges', query_string={'folder': str(folder)}).json


def shown(client, step):
    """The photos that a step worked on."""
    if step == 'people':
        return set(session.state['people']['found'])
    return {p['name'] for p in client.get(f'/api/progress/{step}').json['photos']}


@pytest.fixture
def held(monkeypatch, in_worker):
    """Let reading the second photo wait. Returns (it was reached, go on)."""
    reached, go_on, function = threading.Event(), threading.Event(), dates._read

    @in_worker
    def wait(path):
        if path.name == 'dinner2.png' and not go_on.is_set():
            reached.set()
            assert go_on.wait(30)
        return function(path)
    monkeypatch.setattr(dates, '_read', wait)
    yield reached, go_on
    go_on.set()


# -------------------------------------------------------------------- reading the dates

def test_the_dates_of_a_folder(folder, client, monkeypatch):
    raw_photo(folder / 'camera.rw2')
    (folder / 'broken.jpg').write_bytes(b'not a photo')
    before = snapshot(folder)
    monkeypatch.setattr(images, 'imread_bgr', None)
    monkeypatch.setattr(images, 'imread_gray', None)
    answer = read_dates(client, folder)
    assert (answer['folder'], answer['done'], answer['total']) == (str(folder), 9, 9)
    assert answer['error'] is None and answer['undated'] == 2 and len(answer['times']) == 7
    assert answer['sessions'] == [
        {'first': '2023-11-18T09:49:12', 'last': '2023-11-18T09:49:12', 'count': 1},
        {'first': '2024-06-01T12:04:00', 'last': '2024-06-01T15:10:58', 'count': 3},
        {'first': '2024-06-01T19:02:00', 'last': '2024-06-01T22:47:00', 'count': 3}]
    assert not any(name in json.dumps(answer) for name in ('lunch', 'dinner', 'broken'))
    assert snapshot(folder) == before and not data_folder().exists()


def test_a_folder_without_dates_and_one_without_photos(tmp_path, client):
    save(tmp_path / 'some' / 'a.jpg', scene(1))
    (tmp_path / 'empty').mkdir()
    for name, total in (('some', 1), ('empty', 0)):
        answer = read_dates(client, tmp_path / name)
        assert (answer['total'], answer['undated'], answer['sessions']) == (total, total, [])
        assert answer['error'] is None


def test_a_folder_that_cannot_be_listed(folder, client, monkeypatch):
    def refuse(folder):
        raise PermissionError(13, 'Permission denied', folder)
    monkeypatch.setattr(steps, 'list_images', refuse)
    assert 'Permission denied' in read_dates(client, folder)['error']


def test_the_log_says_where_reading_the_dates_failed(folder, client, monkeypatch, caplog):
    def defect(*args):
        return {}['no such key']
    monkeypatch.setattr(dates, 'read', defect)
    assert read_dates(client, folder)['error'] == "The dates of the photos can't be read: 'no such key'"
    entry = the_entry(caplog, 'web.steps')
    assert entry.getMessage() == "reading the dates failed: 'no such key'"
    assert entry.levelname == 'WARNING' and entry.exc_info[0] is KeyError


def test_the_progress_and_another_folder_meanwhile(folder, tmp_path, client, app, held,
                                                   one_at_a_time):
    reached, go_on = held
    save(tmp_path / 'other' / 'a.jpg', scene(1), taken='2020:01:01 10:00:00')
    client.post('/api/dates', json={'folder': str(folder)})
    assert reached.wait(30)
    first, answer = app.state['dates'], client.get('/api/progress/dates').json
    assert answer['running'] and (answer['done'], answer['total']) == (1, 7)
    assert answer['folder'] == str(folder) and answer['sessions'] == []

    answer = read_dates(client, tmp_path / 'other')
    go_on.set()
    wait_until(lambda: not first['running'], first)
    assert first['cancel'] and first['sessions'] == [] and first['done'] == 1
    assert client.get('/api/progress/dates').json == answer
    assert answer['folder'] == str(tmp_path / 'other') and len(answer['sessions']) == 1


def test_steps_can_run_while_the_dates_are_read(folder, client, held, one_at_a_time):
    reached, go_on = held
    client.post('/api/dates', json={'folder': str(folder)})
    assert reached.wait(30)
    assert start(client, 'cull', folder)['stats']['images'] == 7
    assert client.get('/api/progress/dates').json['running']
    go_on.set()
    assert len(wait_until_done(client, 'dates')['sessions']) == 2


@pytest.mark.parametrize('body', [{}, {'folder': ''}, {'folder': None}, {'folder': ['a']}])
def test_without_a_folder(client, body):
    assert client.post('/api/dates', json=body).status_code == 400


def test_a_folder_with_the_data_is_refused(folder, client, monkeypatch):
    monkeypatch.setenv('PHOTOCURATOR_DATA', str(folder / 'data'))
    response = client.post('/api/dates', json={'folder': str(folder)})
    assert response.status_code == 400 and 'PHOTOCURATOR_DATA' in response.json['error']
    assert client.get('/api/progress/dates').json['folder'] is None


def test_other_websites_are_refused(folder, client):
    evil = {'Origin': 'https://evil.example'}
    assert client.post('/api/dates', json={'folder': str(folder)}, headers=evil).status_code == 403
    for address in ('/api/progress/dates', f'/api/ranges?folder={folder}'):
        assert client.get(address, headers=evil).status_code == 403
        assert client.get(address, headers={'Host': 'evil.example'}).status_code == 403
    assert client.get('/api/progress/dates').json['folder'] is None


# ------------------------------------------------------------------ which range is used

@pytest.mark.parametrize('step', ['cull', *STEPS])
def test_without_an_earlier_step_the_selected_range_is_used(folder, client, model, step):
    if step != 'cull':
        assert ranges(client, folder)[step] == {'used': None, 'next': None, 'from': None}
    progress = start(client, step, folder, **LUNCH)
    assert progress['range'] == LUNCH and shown(client, step) == in_folder(folder, 'lunch')
    if step != 'cull':
        assert ranges(client, folder)[step] == {'used': LUNCH, 'next': None, 'from': None}
    # And the next time again.
    assert start(client, step, folder, **DINNER)['range'] == DINNER
    assert shown(client, step) == in_folder(folder, 'dinner')
    assert start(client, step, folder)['range'] == ALL
    assert shown(client, step) == in_folder(folder, '')


def test_after_a_complete_cull_its_range_is_used(folder, client, model):
    start(client, 'cull', folder, strictness=0.6, **LUNCH)
    for step in STEPS:
        assert ranges(client, folder)[step] == {'used': None, 'next': LUNCH, 'from': 'cull'}
        assert start(client, step, folder, **DINNER)['range'] == LUNCH
        assert shown(client, step) <= in_folder(folder, 'lunch')
        assert ranges(client, folder)[step] == {'used': LUNCH, 'next': LUNCH, 'from': 'cull'}


def test_after_a_complete_cull_of_everything_the_steps_work_on_everything(folder, client, model):
    start(client, 'cull', folder, strictness=0.6)
    assert start(client, 'people', folder, **DINNER)['range'] == ALL
    assert shown(client, 'people') == in_folder(folder, '')


def test_after_a_stopped_cull_the_selected_range_is_used(folder, client, app, monkeypatch,
                                                         one_at_a_time):
    read, seen = images.imread_bgr, []

    def stop(path):
        seen.append(path)
        app.state['cull']['cancel'] = len(seen) == 2
        return read(path)
    monkeypatch.setattr(images, 'imread_bgr', stop)
    assert start(client, 'cull', folder, **LUNCH)['status'].startswith('Stopped at 2/3')
    assert ranges(client, folder)['dedup'] == {'used': None, 'next': None, 'from': None}
    assert start(client, 'dedup', folder, **DINNER)['range'] == DINNER


def test_rank_uses_the_range_of_a_dedup_without_cull(folder, client, model):
    start(client, 'dedup', folder, **LUNCH)
    known = ranges(client, folder)
    assert known['rank'] == {'used': None, 'next': LUNCH, 'from': 'dedup'}
    assert known['dedup'] == {'used': LUNCH, 'next': None, 'from': None}
    assert known['people'] == {'used': None, 'next': None, 'from': None}
    assert start(client, 'rank', folder, **DINNER)['range'] == LUNCH
    assert shown(client, 'rank') <= in_folder(folder, 'lunch')
    assert start(client, 'people', folder, **DINNER)['range'] == DINNER


def test_an_outdated_dedup_does_not_count(folder, client):
    start(client, 'dedup', folder, **LUNCH)
    start(client, 'cull', folder, **DINNER)
    assert ranges(client, folder)['rank'] == {'used': None, 'next': DINNER, 'from': 'cull'}
    assert start(client, 'rank', folder)['range'] == DINNER


def test_a_dedup_with_another_file_type_does_not_count(folder, client):
    """Rank takes the dates of the Dedup that it builds on, and only of that one."""
    start(client, 'dedup', folder, **LUNCH)
    assert start(client, 'rank', folder, **DINNER)['range'] == LUNCH
    client.post('/api/weights', json={'type': 'jpg'})
    assert ranges(client, folder)['rank'] == {'used': LUNCH, 'next': None, 'from': None}
    client.post('/api/weights', json={'type': 'all'})
    assert ranges(client, folder)['rank'] == {'used': LUNCH, 'next': LUNCH, 'from': 'dedup'}
    ranked = start(client, 'rank', folder, type='jpg', **DINNER)      # PNG files count as JPG
    assert ranked['range'] == DINNER
    assert set(names(ranked)) == in_folder(folder, 'dinner')


def test_wrong_dates_matter_if_rank_does_not_build_on_dedup(folder, client, app):
    """The app decides that with the settings of the request, and a refused one changes none."""
    start(client, 'dedup', folder, **LUNCH)
    wrong = {'start': '2024-06-02T10:00', 'end': '2024-06-02T09:59'}
    request = {'folder': str(folder), 'type': 'jpg', **wrong}
    response = client.post('/api/run/rank', json=request)
    assert response.status_code == 400 and 'after' in response.json['error']
    assert app.state['settings'].type == 'all'
    assert start(client, 'rank', folder, **wrong)['range'] == LUNCH


def test_the_range_of_another_folder_does_not_count(folder, tmp_path, client, model):
    god_mode(client, folder, ALL, people_coverage=True)
    other = tmp_path / 'other'
    for name, taken in (('old', '2020:01:01 10:00:00'), ('new', '2024:06:01 12:00:00')):
        save(other / f'{name}.jpg', scene(len(name) + ord(name[0])), taken=taken)
    start(client, 'cull', folder, **LUNCH)
    unknown = {'used': None, 'next': None, 'from': None}
    assert ranges(client, other) == dict.fromkeys(STEPS, unknown)
    assert ranges(client, '') == dict.fromkeys(STEPS, unknown)
    chosen = {'start': '2024-01-01T00:00', 'end': None}
    assert start(client, 'dedup', other, **chosen)['range'] == chosen
    assert shown(client, 'dedup') == {'new.jpg'}


@pytest.mark.parametrize('step', ['cull', *STEPS])
@pytest.mark.parametrize('wrong, message', [
    ({'start': 'yesterday'}, 'start'), ({'end': 5}, 'end'), ({'end': '2024-02-30T10:00'}, 'end'),
    ({'start': '2024-06-02T10:00', 'end': '2024-06-02T09:59'}, 'after')])
def test_a_wrong_range_is_refused(folder, client, app, model, step, wrong, message):
    response = client.post(f'/api/run/{step}', json={'folder': str(folder), **wrong})
    assert response.status_code == 400 and message in response.json['error']
    assert app.state[step]['status'] == 'Idle' and not app.state[step]['running']


def test_a_wrong_range_does_not_matter_after_cull(folder, client):
    """For example, if the user is typing another one while God Mode runs."""
    start(client, 'cull', folder, **LUNCH)
    wrong = {'start': '2024-06-02T10:00', 'end': '2024-06-02T09:59'}
    assert start(client, 'dedup', folder, **wrong)['range'] == LUNCH


@pytest.mark.parametrize('step', ['cull', *STEPS])
def test_nothing_in_the_range(folder, client, app, model, monkeypatch, step):
    """And then the next step uses what is selected by then."""
    monkeypatch.setattr(images, 'imread_bgr', None)
    monkeypatch.setattr(images, 'imread_gray', None)
    between = {'start': '2024-06-01T16:00', 'end': '2024-06-01T18:00'}
    progress = start(client, step, folder, people_coverage=True, **between)
    assert progress['status'].startswith('No photo in this folder was taken in the selected dates')
    assert shown(client, step) == set() and app.state[step]['progress'] == 0
    assert all(about['next'] is None for about in ranges(client, folder).values())


@pytest.mark.parametrize('step', ['cull', *STEPS])
def test_a_photo_out_of_reach_is_named(folder, client, model, monkeypatch, step):
    read = dates._read

    def failing(path):
        if path.name == 'dinner1.png':
            raise PermissionError(errno.EACCES, 'Permission denied')
        return read(path)
    monkeypatch.setattr(dates, '_read', failing)
    status = start(client, step, folder, **DINNER)['status']
    assert "couldn't read 1 file: dinner1.png" in status
    assert shown(client, step) == {'dinner2.png', 'dinner3.png'}
    only = {'start': '2024-06-01T19:02', 'end': '2024-06-01T19:02'}
    status = start(client, 'cull', folder, **only)['status']
    assert status.startswith('No readable photo in this folder was taken in the selected dates')
    assert "couldn't read 1 file: dinner1.png" in status


@pytest.mark.parametrize('step', ['cull', *STEPS])
def test_a_step_can_be_stopped_while_it_reads_the_dates(folder, client, app, model, held,
                                                        one_at_a_time, step):
    reached, go_on = held
    client.post(f'/api/run/{step}', json={'folder': str(folder), **LUNCH})
    assert reached.wait(30)
    status = client.get(f'/api/progress/{step}').json['status']
    assert status.startswith('Reading when the photos were taken (2/7)')
    client.post(f'/api/stop/{step}')
    go_on.set()
    assert wait_until_done(client, step)['status'].startswith('Stopped while reading')
    assert shown(client, step) == set() and not app.state[step].get('complete')


# ------------------------------------------------------------------------- the results

def test_finish_and_the_export_have_only_photos_in_the_range(folder, client, tmp_path, export,
                                                             model):
    ranked = god_mode(client, folder, DINNER)
    finish = client.get('/api/progress/finish').json
    assert names(finish) == names(ranked) and finish['range'] == ranked['range'] == DINNER
    assert names(finish) and set(names(finish)) <= in_folder(folder, 'dinner')
    (tmp_path / 'exports').mkdir()
    result = export(tmp_path / 'exports')
    assert result['exported'] == len(names(ranked))
    (created,) = (tmp_path / 'exports').iterdir()
    assert sorted(p.stem.split('_', 1)[1] + '.png' for p in created.iterdir()) == sorted(
        names(ranked))


@pytest.fixture
def mixed(folder):
    """With photos that Cull or Dedup leave out, in both sessions."""
    for name, img, taken in (
            ('lunch blurry.jpg', blurred(scene(30)), '12:10:00'),
            ('lunch twice.jpg', scene(31), '12:20:00'), ('lunch twice.png', scene(31), '12:30:00'),
            ('dinner blurry.jpg', blurred(scene(32)), '19:10:00'),
            ('dinner twice.jpg', scene(33), '19:20:00'),
            ('dinner twice.png', scene(33), '19:30:00')):
        save(folder / name, img.convert('L'), taken=f'2024:06:01 {taken}')   # nobody in them
    return folder


@pytest.mark.parametrize('coverage', [False, True])
@pytest.mark.parametrize('chosen, options', [
    (LUNCH, ['--to', '2024-06-01 15:10']), (DINNER, ['--from', '2024-06-01 19:02']),
    ({'start': '2024-06-01T13:00', 'end': '2024-06-01T19:20'},
     ['--from', '2024-06-01 13:00', '--to', '2024-06-01 19:20'])])
def test_the_page_and_the_command_line_select_the_same(mixed, client, model, capsys, coverage,
                                                       chosen, options):
    page = god_mode(client, mixed, chosen, topn=3, people_coverage=coverage)
    capsys.readouterr()
    assert cli.main(['run', str(mixed), '--top', '3', '--json', *options,
                     *(['--people-coverage'] if coverage else [])]) == 0
    document = json.loads(capsys.readouterr().out)
    selected = sorted((p for p in document['photos'] if p['rank']), key=lambda p: p['rank'])
    assert len(selected) == 3 and names(page) == [p['name'] for p in selected]
    assert [float(p['score']) for p in page['photos']] == [p['score'] for p in selected]
    if coverage:
        assert document['people']['found'] == page['coverage']['people'] == 2


def test_people_are_the_same_after_rank_and_after_people(folder, client, model):
    def people():
        answer = client.get('/api/people').json
        return [[f['name'] for f in person] for person in answer['people']]
    god_mode(client, folder, LUNCH, people_coverage=True)
    after_rank, about = people(), ranges(client, folder)['people']
    assert about == {'used': LUNCH, 'next': LUNCH, 'from': 'cull'}
    assert sorted(map(sorted, after_rank)) == [['lunch1.png', 'lunch2.png'],
                                               ['lunch2.png', 'lunch3.png']]
    start(client, 'people', folder, **DINNER)
    assert people() == after_rank and ranges(client, folder)['people'] == about


@pytest.mark.parametrize('step', ['cull', *STEPS])
def test_reading_the_dates_does_not_count_for_the_remaining_time(folder, client, model,
                                                                 monkeypatch, step):
    """A step says how long it still takes from how long its photos took so far. Here reading
    the dates takes an hour each time, which is only in the time since the start."""
    late, said, read, say = [0], [], dates.read, steps._say

    def slowly(*args, **options):
        late[0] += 3600
        return read(*args, **options)
    monkeypatch.setattr(dates, 'read', slowly)
    monkeypatch.setattr(steps, 'time', SimpleNamespace(time=lambda: time.time() + late[0]))
    monkeypatch.setattr(steps, '_say', lambda s, text: said.append(text) or say(s, text))
    assert start(client, step, folder, **LUNCH)['outcome'] == 'finished'
    remaining = [text for text in said if 'ETA' in text]
    assert remaining and all(re.search(r'ETA \d+s($| )', text) for text in remaining), remaining
    assert late[0] and re.search(r'(Done in|elapsed) \dh\d\dm', said[-1]), said[-1]
