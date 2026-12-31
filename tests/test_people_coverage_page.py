"""People Coverage in Rank on the page, with a fake model."""

import json
import shutil
import threading
import time

import pytest
from fake_faces import face_photo
from helpers import blurred, raw_photo, save, scene

from curator import cli, faces, images, models


@pytest.fixture
def folder(tmp_path):
    """Red is in several photos, green in two of them, blue and yellow in one, and blue is
    blurred there. The scenes are better than most."""
    folder = tmp_path / 'photos'
    for i in range(4):
        face_photo(folder / f'view{i}.png', seed=10 + i)
    face_photo(folder / 'red1.png', 'red', seed=1)
    face_photo(folder / 'red2.png', 'red', 'green', seed=2)
    face_photo(folder / 'red3.png', 'red', 'green', seed=3)
    face_photo(folder / 'both.png', 'yellow', 'blue', seed=4, blurred=['blue'])
    save(folder / 'blurry.png', blurred(scene(5).convert('L')))
    return folder


def start(client, step, folder, **options):
    """Run a step like the page does, and wait for the end. Returns the progress."""
    response = client.post(f'/api/run/{step}', json={'folder': str(folder), **options})
    assert response.json == {'ok': True}
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        progress = client.get(f'/api/progress/{step}').json
        if not progress['running'] and progress['status'] != 'Idle':
            return progress
        time.sleep(0.01)
    pytest.fail(f'{step} did not finish: {progress}')


def god_mode(client, folder, **options):
    for step in ('cull', 'dedup'):
        start(client, step, folder, opt={'cull': 1.0, 'dedup': 0.8}[step])
    return start(client, 'rank', folder, **options)


def names(answer):
    return [p['name'] for p in answer['photos']]


def missing(answer):
    return sorted((f['name'], f['reason']) for f in answer['coverage']['missing'])


def choose(client, **options):
    return client.post('/api/weights', json=options).json


@pytest.mark.parametrize('top', [1, 2, 4, 6, 50])
def test_the_page_and_the_command_line_select_the_same(folder, client, model, capsys, top):
    page = god_mode(client, folder, topn=top, people_coverage=True)
    capsys.readouterr()
    assert cli.main(['run', str(folder), '--top', str(top), '--people-coverage', '--json']) == 0
    document = json.loads(capsys.readouterr().out)
    chosen = sorted((p for p in document['photos'] if p['rank']), key=lambda p: p['rank'])
    assert names(page) == [p['name'] for p in chosen]
    assert [p['for_coverage'] for p in page['photos']] == [bool(p['detail']) for p in chosen]
    assert document['people'] == {
        'found': page['coverage']['people'], 'covered': page['coverage']['covered'],
        'not_covered': len(page['coverage']['missing']), 'ignored': 0}


def test_what_the_page_says(folder, client, model):
    page = god_mode(client, folder, topn=6, people_coverage=True)
    assert page['status'].startswith('Done') and page['progress'] == 100
    assert page['coverage']['applied'] and page['coverage']['people'] == 4
    assert missing(page) == [('both.png', 'Only face is blurred')]
    assert client.get(page['coverage']['missing'][0]['thumb']).status_code == 200
    page = choose(client, topn=1)
    assert missing(page) == [('both.png', 'No place left'), ('both.png', 'Only face is blurred')]


def test_off_is_the_standard_selection(folder, client, model, monkeypatch):
    standard = god_mode(client, folder, topn=4)
    assert model.calls == 0 and standard['coverage'] is None
    page = start(client, 'rank', folder, topn=4, people_coverage=True)
    assert names(page) != names(standard) and model.calls == 9
    monkeypatch.setattr(images, 'imread_bgr', None)
    off = choose(client, topn=4, people_coverage=False)
    assert off['photos'] == standard['photos'] and off['coverage'] is None
    again = choose(client, topn=4, people_coverage=True)
    assert again['photos'] == page['photos'] and again['coverage'] == page['coverage']


def test_switching_on_without_having_looked_for_faces(folder, client, model):
    standard = god_mode(client, folder, topn=4)
    page = choose(client, topn=4, people_coverage=True)
    assert page['photos'] == standard['photos'] and model.calls == 0
    assert not page['coverage']['applied'] and 'Press Start' in page['coverage']['message']


def test_a_removed_photo_is_replaced(folder, client, model):
    page = god_mode(client, folder, topn=4, people_coverage=True)
    green = [n for n in names(page) if n in ('red2.png', 'red3.png')]
    path = str(folder / green[0])
    page = client.post('/api/exclude', json={'path': path}).json
    assert green[0] not in names(page) and len(names(page)) == 4
    assert {'red2.png', 'red3.png'} - {green[0]} < set(names(page))
    page = client.post('/api/exclude', json={'path': str(folder / 'both.png')}).json
    assert missing(page) == [('both.png', 'Only face is blurred'),
                             ('both.png', 'You left out their photos')]
    page = client.post('/api/restore', json={'all': True}).json
    assert green[0] in names(page) and missing(page) == [('both.png', 'Only face is blurred')]


def test_a_photo_marked_blurry_afterwards(folder, client, model):
    page = god_mode(client, folder, topn=6, people_coverage=True)
    assert 'both.png' in names(page)
    client.post('/api/toggle-status', json={'path': str(folder / 'both.png'), 'tier': 'blurry'})
    page = client.get('/api/progress/rank').json
    assert 'both.png' not in names(page)
    assert 'both.png' not in names(start(client, 'rank', folder, topn=6, people_coverage=True))


def test_a_photo_marked_blurry_and_then_sharp_again(folder, client, model):
    """The button in Cull goes from sharp over blurry back to sharp."""
    before = god_mode(client, folder, topn=6, people_coverage=True)
    for tier in ('blurry', 'sharp'):
        client.post('/api/toggle-status', json={'path': str(folder / 'both.png'), 'tier': tier})
    page = client.get('/api/progress/rank').json
    assert names(page) == names(before) and missing(page) == missing(before)


def test_someone_whose_only_photo_cannot_be_read_any_more(folder, client, model, monkeypatch):
    """The faces were found, but then their sharpness could not be measured."""
    measuring = faces.measuring_sharpness

    def fails(those):
        values = measuring(those)
        return lambda path: (None, False) if path.name == 'both.png' else values(path)
    monkeypatch.setattr(faces, 'measuring_sharpness', fails)
    page = god_mode(client, folder, topn=4, people_coverage=True)
    assert len(client.get('/api/people').json['people']) == page['coverage']['people'] == 4
    assert page['coverage']['covered'] == 2
    assert missing(page) == [('both.png', "Photo couldn't be read")] * 2


@pytest.mark.parametrize('calls', [0, 3])
def test_a_stopped_run(folder, client, app, model, calls, one_at_a_time):
    standard = god_mode(client, folder, topn=4)
    find = type(model).__call__

    def stop(bgr):
        app.state['rank']['cancel'] = model.calls == calls
        return find(model, bgr)
    app.state.update(people_coverage=True)
    app.run_rank(str(folder), model=stop)
    page = client.get('/api/progress/rank').json
    assert page['status'].startswith('Stopped') and 'not applied' in page['status']
    assert page['photos'] == standard['photos'] and not page['coverage']['applied']
    done = model.calls
    page = start(client, 'rank', folder, topn=4, people_coverage=True)
    assert model.calls == 9 and done == calls + 1 and page['coverage']['applied']


def test_the_standard_selection_is_shown_meanwhile(folder, client, app, model, monkeypatch,
                                                   in_worker):
    standard = god_mode(client, folder, topn=4)
    reached, go_on = threading.Event(), threading.Event()
    find = type(model).__call__

    @in_worker
    def wait(bgr):
        reached.set()
        assert go_on.wait(30)
        return find(model, bgr)
    monkeypatch.setattr(models, 'load', lambda entry: wait)
    client.post('/api/run/rank', json={'folder': str(folder), 'topn': 4, 'people_coverage': True})
    assert reached.wait(30)
    page = client.get('/api/progress/rank').json
    go_on.set()
    assert page['running'] and page['photos'] == standard['photos']
    assert page['coverage'] == {'applied': False,
                                'message': 'People are not taken into account yet.'}
    assert 'not taken into account yet' in page['status'] and 'final' not in page['status']
    while client.get('/api/progress/rank').json['running']:
        time.sleep(0.01)


def test_people_shows_the_same_and_decodes_nothing(folder, client, model, monkeypatch):
    page = god_mode(client, folder, people_coverage=True)
    people = client.get('/api/people').json['people']
    assert len(people) == page['coverage']['people'] == 4 and model.calls == 9
    monkeypatch.setattr(images, 'imread_bgr', None)
    assert start(client, 'people', folder)['status'].startswith('Done')
    assert client.get('/api/people').json['people'] == people


def test_how_alike_faces_must_be(folder, client, monkeypatch, model, one_at_a_time):
    import numpy as np

    def someone(bgr):              # each photo is a bit different: similarity 0.5
        model.calls += 1
        v = np.zeros(128, np.float32)
        v[0] = v[model.calls] = 0.5 ** 0.5
        return [faces.Face((0.1, 0.1, 0.8, 0.8), (0,) * 10, 100, 1, v)]
    monkeypatch.setattr(models, 'load', lambda entry: someone)
    page = god_mode(client, folder, people_coverage=True, alike=0.45)
    assert page['coverage']['people'] == 1
    monkeypatch.setattr(images, 'imread_bgr', None)
    page = choose(client, alike=0.55)
    assert page['coverage']['people'] == 9
    assert len(client.get('/api/people', query_string={'alike': 0.55}).json['people']) == 9


@pytest.mark.parametrize('alike', [0.29, 0.61, 'nan', 'x', None])
def test_a_limit_out_of_range_is_refused(folder, client, app, model, alike):
    for response in (client.post('/api/weights', json={'alike': alike}),
                     client.post('/api/run/rank', json={'folder': str(folder), 'alike': alike})):
        assert response.status_code == 400 and '0.3 to 0.6' in response.json['error']
    assert app.state['alike'] == 0.4 and app.state['rank']['status'] == 'Idle'


def test_nobody_in_the_photos(tmp_path, client, model):
    for i in range(3):
        face_photo(tmp_path / 'photos' / f'{i}.png', seed=i)
    standard = god_mode(client, tmp_path / 'photos', topn=2)
    page = start(client, 'rank', tmp_path / 'photos', topn=2, people_coverage=True)
    assert page['photos'] == standard['photos']
    assert page['coverage'] == {'applied': True, 'people': 0, 'covered': 0, 'ignored': [],
                                'missing': []}


def test_the_models_are_missing(folder, client, app):
    response = client.post('/api/run/rank', json={'folder': str(folder), 'people_coverage': True})
    assert response.status_code == 400 and 'Press Install' in response.json['error']
    assert app.state['rank']['status'] == 'Idle' and not models.models_folder().exists()


def test_the_export_has_the_photos_of_the_page(folder, client, model, export, tmp_path):
    god_mode(client, folder, topn=50, people_coverage=True)
    page = choose(client, topn=4)
    (tmp_path / 'exports').mkdir()
    result = export(tmp_path / 'exports', 'originals', topn=4)
    exported = sorted(p.name for p in (tmp_path / 'exports').glob('*/*'))
    assert result['exported'] == 4
    assert exported == [f'{i:03d}_{name}' for i, name in enumerate(names(page), 1)]


def test_the_selection_is_only_made_again_if_something_changed(folder, client, app, model,
                                                               monkeypatch):
    god_mode(client, folder, people_coverage=True)
    calls, function = [], app.with_everyone
    monkeypatch.setattr(app, 'with_everyone', lambda *a: calls.append(a) or function(*a))
    client.get('/api/progress/rank'), client.get('/api/progress/rank')
    assert calls == []
    for options in ({'topn': 3}, {'alike': 0.5}, {'weights': {'color': 50}}):
        choose(client, **options), client.get('/api/progress/rank')
    assert len(calls) == 3


def test_the_pair_setting_was_changed_after_dedup(tmp_path, client, model):
    raw_photo(tmp_path / 'photos' / 'pair.rw2')
    save(tmp_path / 'photos' / 'pair.jpg', scene(1))
    face_photo(tmp_path / 'photos' / 'red.png', 'red')
    start(client, 'dedup', tmp_path / 'photos', pair='raw')
    standard = start(client, 'rank', tmp_path / 'photos', pair='jpg')
    page = start(client, 'rank', tmp_path / 'photos', pair='jpg', people_coverage=True)
    assert page['coverage']['people'] == 1
    assert names(page) == names(standard) and 'pair.rw2' in names(page)


def test_photos_that_only_cull_left_out(tmp_path, client, model):
    """All photos are blurry for Cull, but one has a sharp face."""
    save(tmp_path / 'photos' / '1.png', blurred(scene(1).convert('L')))
    face_photo(tmp_path / 'photos' / '2.png', 'red')
    for step in ('cull', 'dedup'):
        start(client, step, tmp_path / 'photos')
    page = start(client, 'rank', tmp_path / 'photos', topn=5, people_coverage=True)
    assert '2.png' in names(page) and page['coverage']['covered'] == 1


# --------------------------------------------------------------------- ignored people

def ignore(client, *photos, ignored=True):
    """Ignore everyone in the People view who is exactly in these photos, or no longer."""
    answer = client.get('/api/people').json
    ((*those,),) = [person for person in answer['people'] + answer['ignored']
                    if tuple(f['name'] for f in person) == photos]
    response = client.post('/api/people/ignore', json={
        'faces': [{'path': f['path'], 'number': f['number']} for f in those], 'ignored': ignored})
    assert response.json == {'ok': True}


GREEN = ('red2.png', 'red3.png')


@pytest.fixture
def without_blue(folder):
    """Now yellow is alone in the photo with the lowest score."""
    face_photo(folder / 'both.png', 'yellow', seed=19)
    return folder


def test_the_selection_follows_at_once(without_blue, client, model, monkeypatch):
    folder = without_blue
    standard = god_mode(client, folder, topn=4)
    page = start(client, 'rank', folder, topn=4, people_coverage=True)
    assert 'both.png' in set(names(page)) - set(names(standard))
    assert page['coverage']['people'] == 3
    monkeypatch.setattr(images, 'imread_bgr', None)
    ignore(client, 'both.png')
    changed = client.get('/api/progress/rank').json
    (yellow,) = client.get('/api/people').json['ignored']
    assert 'both.png' not in names(changed) and changed['coverage'] == {
        'applied': True, 'people': 2, 'covered': 2, 'missing': [], 'ignored': [
            {**{k: yellow[0][k] for k in ('name', 'path', 'thumb')}, 'reason': 'Ignored'}]}
    ignore(client, 'both.png', ignored=False)
    assert client.get('/api/progress/rank').json == page
    for photos in (('both.png',), GREEN, ('red1.png', *GREEN)):
        ignore(client, *photos)
    everyone = client.get('/api/progress/rank').json
    assert everyone['photos'] == standard['photos'] and len(everyone['coverage']['ignored']) == 3
    assert {**everyone['coverage'], 'ignored': []} == {
        'applied': True, 'people': 0, 'covered': 0, 'missing': [], 'ignored': []}


@pytest.mark.parametrize('top', [1, 4, 50])
def test_the_same_selection_as_the_command_line_with_ignored_people(without_blue, client, model,
                                                                    capsys, top):
    god_mode(client, without_blue, topn=top, people_coverage=True)
    ignore(client, 'both.png')
    page = client.get('/api/progress/rank').json
    capsys.readouterr()
    assert cli.main(['run', str(without_blue), '--top', str(top), '--people-coverage',
                     '--json']) == 0
    document = json.loads(capsys.readouterr().out)
    chosen = sorted((p for p in document['photos'] if p['rank']), key=lambda p: p['rank'])
    assert names(page) == [p['name'] for p in chosen]
    assert document['people'] == {
        'found': 3, 'covered': page['coverage']['covered'],
        'not_covered': len(page['coverage']['missing']), 'ignored': 1}
    assert len(page['coverage']['ignored']) == 1
    # Rank also uses it when it runs again.
    again = start(client, 'rank', without_blue, topn=top, people_coverage=True)
    assert again['photos'] == page['photos'] and again['coverage'] == page['coverage']


def test_the_faces_of_those_who_are_missing(folder, client, model):
    """Their position is among the people who count."""
    god_mode(client, folder, topn=6, people_coverage=True)
    ignore(client, *GREEN)
    answer = client.get('/api/people').json
    blue = next(f for person in answer['people'] for f in person
                if f['name'] == 'both.png' and f['number'] == 0)      # blue is found first
    page = client.get('/api/progress/rank').json
    assert missing(page) == [('both.png', 'Only face is blurred')]
    assert page['coverage']['missing'][0]['thumb'] == blue['thumb']
    (green,) = page['coverage']['ignored']
    assert green['name'] in GREEN and client.get(green['thumb']).status_code == 200


def test_rank_of_another_folder_is_not_affected(folder, client, model, tmp_path):
    """It has the same photos."""
    other = tmp_path / 'other'
    shutil.copytree(folder, other)
    page = god_mode(client, other, topn=4, people_coverage=True)
    start(client, 'people', folder)
    ignore(client, *GREEN)
    assert client.get('/api/progress/rank').json == page
    assert page['coverage']['ignored'] == []
    start(client, 'people', other)
    ignore(client, *GREEN)
    assert len(client.get('/api/progress/rank').json['coverage']['ignored']) == 1


def test_the_selection_is_only_made_again_if_who_is_ignored_changed(folder, client, app, model,
                                                                    monkeypatch):
    god_mode(client, folder, people_coverage=True)
    calls, function = [], app.with_everyone
    monkeypatch.setattr(app, 'with_everyone', lambda *a: calls.append(a) or function(*a))
    for ignored, count in ((True, 1), (True, 1), (False, 2), (False, 2)):
        ignore(client, *GREEN, ignored=ignored)
        client.get('/api/progress/rank'), client.get('/api/progress/rank')
        assert len(calls) == count
