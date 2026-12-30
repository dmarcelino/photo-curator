"""Finish on the page, with fake models: looking for improvements is a step of its own, for the
same TOP N that Rank shows."""

import threading
import time

import pytest
from fake_faces import distant_photo
from helpers import save, scene

import photo_curator as app
from curator import bodies, faces, images, models
from curator.measure import CHANGED
from curator.pipeline import Analysis, Settings
from curator.store import open_store
from test_crops_page import marks, photo
from test_people_coverage_page import choose, god_mode as up_to_rank, names, start


@pytest.fixture
def folder(tmp_path, body_model):
    folder = tmp_path / 'photos'
    distant_photo(folder / 'far1.png', 'red', seed=1)
    distant_photo(folder / 'far2.png', 'red', 'green', seed=2)
    distant_photo(folder / 'near.png', 'blue', seed=3, size=(700, 300), start=300)
    save(folder / 'view.png', scene(10, (400, 300)).convert('L'))
    return folder


@pytest.fixture
def held(monkeypatch, body_model):
    """Let the model for bodies wait. Returns (it was reached, go on)."""
    reached, go_on, load = threading.Event(), threading.Event(), models.load

    def wait(bgr):
        reached.set()
        assert go_on.wait(30)
        return body_model(bgr)
    monkeypatch.setattr(models, 'load',
                        lambda entry: wait if entry is bodies.CURRENT else load(entry))
    yield reached, go_on
    go_on.set()


def refusal(client, folder, **options):
    response = client.post('/api/run/finish', json={
        'folder': str(folder), 'suggest_crops': True, **options})
    assert response.status_code == 400
    return response.json['error']


def wait_until_done(client, step='finish'):
    deadline = time.monotonic() + 30
    while client.get(f'/api/progress/{step}').json['running']:
        assert time.monotonic() < deadline
        time.sleep(0.01)


def selection(answer):
    return [(p['name'], p['rank'], p['score']) for p in answer['photos']]


# --------------------------------------------------------- the photos of an earlier ranking

def test_the_photos_of_an_earlier_analysis(folder):
    with open_store() as store:
        photos = Analysis(store, folder, Settings()).photos
        distant_photo(folder / 'new.png', 'red', seed=8)
        save(folder / 'far1.png', scene(7))
        (folder / 'view.png').unlink()
        analysis, found = Analysis(store, folder, Settings(), photos=photos), {}
        analysis.people(faces.CURRENT, models.load(faces.CURRENT), found, lambda *progress: None)
    assert set(found) == {'far2.png', 'near.png'}
    assert set(analysis.problems) == {'far1.png', 'view.png'}
    assert analysis.problems['far1.png'] == CHANGED


def test_photos_that_changed_since_rank(folder, client, model, body_model):
    up_to_rank(client, folder)
    start(client, 'finish', folder, suggest_crops=True)
    distant_photo(folder / 'new.png', 'red', seed=8)
    distant_photo(folder / 'far1.png', 'red', seed=9)
    calls = model.calls, body_model.calls
    answer = start(client, 'finish', folder)
    assert marks(answer) == {'far2.png': False} and (model.calls, body_model.calls) == calls
    assert 'changed since Rank, so run it again: 1 file: far1.png' in answer['status']


# --------------------------------------------------------------------------- the search

def test_rank_does_not_look_for_crops(folder, client, model, body_model):
    answer = up_to_rank(client, folder, suggest_crops=True)
    assert model.calls == body_model.calls == 0 and marks(answer) == {}
    assert not answer['crop_suggestions']['complete']
    assert 'Press Start' in answer['crop_suggestions']['message']
    start(client, 'rank', folder, people_coverage=True)
    assert model.calls == 4 and body_model.calls == 0


@pytest.mark.parametrize('first', ['rank', 'people'])
def test_known_faces_are_not_looked_for_again(folder, client, model, body_model, first):
    up_to_rank(client, folder, people_coverage=first == 'rank')
    if first == 'people':
        start(client, 'people', folder)
    assert model.calls == 4
    answer = start(client, 'finish', folder, suggest_crops=True)
    assert model.calls == 4 and body_model.calls == 2 and len(marks(answer)) == 2


def test_the_selection_stays_the_same(folder, client, held):
    before = up_to_rank(client, folder, topn=3, people_coverage=True)
    client.post('/api/exclude', json={'path': before['photos'][0]['path']})
    before = client.get('/api/progress/rank').json
    client.post('/api/run/finish', json={'folder': str(folder), 'suggest_crops': True})
    reached, go_on = held
    assert reached.wait(30)
    during = client.get('/api/progress/finish').json
    assert during['running'] and not during['crop_suggestions']['complete']
    assert 'Press Start' not in during['crop_suggestions']['message']
    go_on.set()
    wait_until_done(client)
    after = client.get('/api/progress/finish').json
    assert selection(before) == selection(during) == selection(after)
    assert before['removed'] == during['removed'] == after['removed'] == 1
    assert before['coverage'] == during['coverage'] == after['coverage']
    assert client.get('/api/progress/rank').json['photos'] == after['photos']


def test_photos_that_are_not_selected_are_searched_too(folder, client, body_model):
    up_to_rank(client, folder, topn=1)
    start(client, 'finish', folder, suggest_crops=True)
    assert body_model.calls == 2
    assert set(marks(choose(client, topn=4))) == {'far1.png', 'far2.png'}


def test_crops_can_be_accepted_during_the_search(folder, client, held, one_at_a_time):
    up_to_rank(client, folder)
    reached, go_on = held
    go_on.set()
    start(client, 'finish', folder, suggest_crops=True)
    go_on.clear(), reached.clear()
    with open_store() as store:                         # so that the search is slow again
        store.delete_measurements(bodies.CURRENT.step)
    client.post('/api/run/finish', json={'folder': str(folder)})
    assert reached.wait(30)
    answer = client.post('/api/crop', json={'path': str(folder / 'far1.png'),
                                            'kind': 'same'}).json
    assert client.get('/api/progress/finish').json['running']
    assert photo(answer, 'far1.png')['cropped']
    go_on.set()
    wait_until_done(client)
    assert photo(client.get('/api/progress/finish').json, 'far1.png')['cropped']


# ------------------------------------------------------------------------- refusing it

def test_it_needs_a_ranking(folder, client, model, body_model):
    assert refusal(client, folder) == 'Rank this folder first'
    start(client, 'cull', folder)
    assert refusal(client, folder) == 'Rank this folder first'
    assert model.calls == body_model.calls == 0 and app.state['finish'] == app._blank()


def test_another_folder(folder, client, tmp_path, model, body_model):
    save(tmp_path / 'other' / 'one.png', scene(1))
    up_to_rank(client, folder)
    assert refusal(client, tmp_path / 'other') == 'Rank this folder first'
    assert app.state['folder'] == str(folder) and app.load_recents() == [str(folder)]
    assert model.calls == body_model.calls == 0 and app.state['finish'] == app._blank()


def test_nothing_is_switched_on(folder, client, model, body_model):
    up_to_rank(client, folder)
    assert 'Switch on' in refusal(client, folder, suggest_crops=False)
    assert model.calls == body_model.calls == 0 and app.state['finish'] == app._blank()


def test_while_the_search_is_running(folder, client, held, body_model):
    up_to_rank(client, folder)
    client.post('/api/run/finish', json={'folder': str(folder), 'suggest_crops': True})
    # At once, whether or not it has begun.
    assert 'still running' in refusal(client, folder)
    held[1].set()
    wait_until_done(client)
    assert body_model.calls == 2


def test_while_rank_is_running(folder, client, monkeypatch, body_model):
    up_to_rank(client, folder)
    go_on, run = threading.Event(), app.run_rank

    def late(*options):
        assert go_on.wait(30)
        run(*options)
    monkeypatch.setattr(app, 'run_rank', late)
    client.post('/api/run/rank', json={'folder': str(folder)})
    assert 'still running' in refusal(client, folder)
    go_on.set()
    wait_until_done(client, 'rank')
    assert body_model.calls == 0 and app.state['finish'] == app._blank()


@pytest.mark.parametrize('damaged', ['FINDER', 'bodies'])
def test_a_damaged_model(folder, client, monkeypatch, model, body_model, damaged):
    ranked = up_to_rank(client, folder)
    entry = faces.FINDER if damaged == 'FINDER' else bodies.CURRENT

    def check(asked):
        if asked is entry:
            raise models.IncludedError('a.onnx is part of Photo Curator, but is missing or '
                                       'damaged. Download Photo Curator again')
        return True
    monkeypatch.setattr(models, 'is_installed', check)
    monkeypatch.setattr(models, 'load', lambda asked: check(asked) and asked.load({}))
    error = refusal(client, folder)
    assert error == ('a.onnx is part of Photo Curator, but is missing or damaged. '
                     'Download Photo Curator again.')
    assert client.get('/api/crops/problems').json == {'problems': [error]}
    assert model.calls == body_model.calls == 0 and app.state['finish'] == app._blank()
    assert choose(client)['photos'] == ranked['photos']


@pytest.mark.parametrize('coverage', [False, True])
def test_people_recognition_is_not_loaded(folder, client, monkeypatch, coverage):
    """Neither if it is missing, nor if it is there."""
    loaded, load = [], models.load
    up_to_rank(client, folder, people_coverage=coverage)
    monkeypatch.setattr(models, 'load', lambda entry: loaded.append(entry) or load(entry))
    assert len(marks(start(client, 'finish', folder, suggest_crops=True))) == 2
    assert loaded == [faces.FINDER, bodies.CURRENT]


def test_nothing_that_is_saved_describes_a_face(folder, client):
    up_to_rank(client, folder)
    start(client, 'finish', folder, suggest_crops=True)
    with open_store() as store:
        saved = store._query("SELECT step, \"values\" FROM measurement WHERE step LIKE 'faces%'")
    assert len(saved) == 4 and {step for step, _ in saved} == {faces.FINDER.step}
    assert not any('vector' in values for _, values in saved)


def test_a_search_for_an_earlier_ranking(folder, client, held, tmp_path):
    """It ends after Rank has run again, for a folder with a photo of the same name."""
    up_to_rank(client, folder)
    client.post('/api/run/finish', json={'folder': str(folder), 'suggest_crops': True})
    reached, go_on = held
    assert reached.wait(30)
    save(tmp_path / 'other' / 'far1.png', scene(1))
    ranked = start(client, 'rank', tmp_path / 'other')
    go_on.set()
    wait_until_done(client)
    answer = client.get('/api/progress/finish').json
    assert names(answer) == ['far1.png'] and answer['photos'] == ranked['photos']
    assert marks(answer) == {} and not answer['crop_suggestions']['complete']


# ------------------------------------------------------------------- what Rank says about it

@pytest.mark.parametrize('covering', [False, True])
def test_the_progress_of_rank(folder, client, monkeypatch, covering):
    """Four photos to score, and with People Coverage twice as many steps for faces."""
    said, say = [], app._say
    monkeypatch.setattr(app, '_say', lambda s, text: (
        said.append((s['progress'], text)) if s is app.state['rank'] else None) or say(s, text))
    answer = up_to_rank(client, folder, suggest_crops=True, people_coverage=covering)
    steps = [progress for progress, _ in said[:-1]]
    assert steps == ([8, 16, 25, 33, 41, 50, 58, 66, 75, 83, 91, 99] if covering
                     else [25, 50, 75, 100])
    looking = [text for _, text in said if 'looking for faces' in text]
    assert len(looking) == (4 if covering else 0)
    assert all('not taken into account yet' in text for text in looking)
    assert not any('crop' in text for _, text in said)
    assert answer['progress'] == 100 and 'Finish comes next' in answer['status']


# ------------------------------------------------------------- what both steps show

def test_whose_ranking_it_is(folder, client):
    assert client.get('/api/progress/finish').json['folder'] is None
    assert choose(client)['folder'] is None
    up_to_rank(client, folder)
    assert choose(client)['folder'] == str(folder)


def test_a_mark_in_cull(folder, client):
    def mark(name, tier):
        client.post('/api/toggle-status', json={'path': str(folder / name), 'tier': tier})
        return client.get('/api/progress/finish').json['cull_changed']
    before = up_to_rank(client, folder)
    assert not before['cull_changed']
    assert not mark('far1.png', 'soft') and not mark('far1.png', 'sharp')
    assert mark('far1.png', 'blurry') and mark('far1.png', 'blurry')
    after = choose(client)
    assert after['cull_changed'] and names(after) == names(before)      # until Rank runs again
    ranked = start(client, 'rank', folder)
    assert not ranked['cull_changed'] and 'far1.png' not in names(ranked)
    assert mark('far1.png', 'soft')                                     # kept again


def test_a_mark_in_another_folder(folder, client, tmp_path):
    save(tmp_path / 'other' / 'far1.png', scene(1))
    up_to_rank(client, folder)
    start(client, 'cull', tmp_path / 'other')
    client.post('/api/toggle-status', json={'path': str(tmp_path / 'other' / 'far1.png'),
                                            'tier': 'blurry'})
    assert app.state['cull']['blurry'] == 1 and not choose(client)['cull_changed']


def test_photos_that_people_coverage_does_not_need_again(folder, client, monkeypatch):
    """Opening Rank or Finish again decodes nothing."""
    before = up_to_rank(client, folder, topn=2, people_coverage=True, suggest_crops=True)
    start(client, 'finish', folder)
    monkeypatch.setattr(images, 'imread_bgr', None)
    assert selection(choose(client, topn=2)) == selection(before)


# --------------------------------------------------------------- removing photos

def remove(client, path, step):
    return client.post('/api/exclude', json={'path': path, 'step': step}).json


def paths(page):
    return [p['path'] for p in page['photos']]


def test_only_rank_replaces_a_removed_photo(folder, client, tmp_path, export):
    best = paths(up_to_rank(client, folder, topn=5))
    top = paths(client.post('/api/weights', json={'topn': 3}).json)
    assert top == best[:3]
    page = remove(client, top[1], 'rank')
    assert paths(page) == [best[0], best[2], best[3]]
    assert (page['removed'], page['taken_out']) == (1, 0)

    page = remove(client, best[0], 'finish')
    assert paths(page) == [best[2], best[3]] and [p['rank'] for p in page['photos']] == [1, 2]
    assert (page['removed'], page['taken_out']) == (2, 1)
    assert paths(client.get('/api/progress/rank').json) == paths(page)      # Rank agrees
    (tmp_path / 'out').mkdir()
    assert export(tmp_path / 'out', 'originals', topn=3)['exported'] == 2

    # It stays removed, and only leaves a gap if it would be in the TOP N.
    assert paths(client.post('/api/weights', json={'topn': 4}).json) == best[2:5]
    page = client.post('/api/restore', json={'all': True}).json
    assert paths(page) == best[:4] and (page['removed'], page['taken_out']) == (0, 0)


def test_rank_again_fills_the_selection(folder, client):
    top = paths(up_to_rank(client, folder, topn=3))
    assert len(paths(remove(client, top[0], 'finish'))) == 2
    page = start(client, 'rank', folder, topn=3)
    assert paths(page) == top and page['removed'] == 0


def test_who_appears_without_a_photo_removed_in_finish(folder, client):
    """Nobody else is chosen for them, and the others keep their photos."""
    page = up_to_rank(client, folder, topn=4, people_coverage=True)
    assert page['coverage']['missing'] == []
    seen = page['coverage']['covered']
    for path in paths(page):
        after = remove(client, path, 'finish')
        assert paths(after) == [p for p in paths(page) if p != path]
        lost = after['coverage']['missing']
        assert {m['reason'] for m in lost} <= {'You removed them in Finish'}
        assert after['coverage']['covered'] == seen - len(lost)
        client.post('/api/restore', json={'all': True})
    for path in paths(page):
        after = remove(client, path, 'finish')
    assert after['photos'] == [] and after['coverage']['covered'] == 0
    assert len(after['coverage']['missing']) == seen > 0


# ------------------------------------------------------------- a Rank that ended early

def test_a_rank_that_was_stopped_says_so(folder, client, app, monkeypatch, one_at_a_time):
    """After two of four photos. Finish could export those as if they were the best."""
    say, asked = app._say, []

    def stop_at_the_third(s, text):
        say(s, text)
        if text.startswith('Ranking'):
            asked.append(client.get('/api/progress/rank').json['only_scored'])
            s['cancel'] = len(asked) == 2
    monkeypatch.setattr(app, '_say', stop_at_the_third)
    stopped = start(client, 'rank', folder)
    assert len(stopped['photos']) == 2 and stopped['status'].startswith('Stopped')
    assert stopped['only_scored'] == {'scored': 2, 'total': 4}
    assert client.get('/api/progress/finish').json['only_scored'] == stopped['only_scored']
    assert asked == [None, None]             # while it runs, the progress says it

    monkeypatch.setattr(app, '_say', say)
    complete = start(client, 'rank', folder)
    assert len(complete['photos']) == 4 and complete['only_scored'] is None


def test_the_selection_is_final_before_the_photos_that_are_left_out(folder, client, app,
                                                                    monkeypatch):
    """Stopping while Rank scores those leaves nothing out of the TOP N."""
    start(client, 'cull', folder)
    client.post('/api/toggle-status', json={'path': str(folder / 'near.png'), 'tier': 'blurry'})
    say = app._say

    def stop(s, text):
        say(s, text)
        s['cancel'] = s['cancel'] or 'also scoring' in text
    monkeypatch.setattr(app, '_say', stop)
    page = start(client, 'rank', folder)
    assert len(page['photos']) > 0 and page['only_scored'] is None
