"""Finish on the page, with fake models: looking for improvements is a step of its own, for the
same TOP N that Rank shows."""

import threading
import time

import pytest
from fake_faces import distant_photo, distant_photos
from helpers import save, scene
from page_helpers import (choose, crop_marks as marks, names, photo, start, up_to_rank,
                          wait_until_done)

from curator import bodies, dates, faces, images, models
from curator.measure import CHANGED
from curator.pipeline import DEFAULT_WEIGHTS, Analysis, Settings
from curator.store import open_store
from web import app, session, steps as web_steps, system


@pytest.fixture
def folder(tmp_path, body_model):
    return distant_photos(tmp_path / 'photos')


@pytest.fixture
def held(monkeypatch, body_model, in_worker):
    """Let the model for bodies wait. Returns (it was reached, go on)."""
    reached, go_on, load = threading.Event(), threading.Event(), models.load

    @in_worker
    def wait(bgr):
        reached.set()
        assert go_on.wait(30)
        return body_model(bgr)
    monkeypatch.setattr(models, 'load',
                        lambda entry: wait if entry is bodies.CURRENT else load(entry))
    yield reached, go_on
    go_on.set()


def refusal(client, folder, status=400, **options):
    response = client.post('/api/run/finish', json={
        'folder': str(folder), 'suggest_crops': True, **options})
    assert response.status_code == status
    return response.json['error']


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
    assert 'Press Start' in answer['not_searched']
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
    client.post('/api/decision', json={'path': before['photos'][0]['path'], 'choice': 'removed'})
    before = client.get('/api/progress/rank').json
    client.post('/api/run/finish', json={'folder': str(folder), 'suggest_crops': True})
    reached, go_on = held
    assert reached.wait(30)
    during = client.get('/api/progress/finish').json
    assert during['running'] and not during['crop_suggestions']['complete']
    assert 'Press Start' not in during['not_searched']
    go_on.set()
    wait_until_done(client, 'finish')
    after = client.get('/api/progress/finish').json
    assert selection(before) == selection(during) == selection(after)
    assert before['removed'] == during['removed'] == after['removed'] == 1
    assert before['coverage'] == during['coverage'] == after['coverage']
    assert client.get('/api/progress/rank').json['photos'] == after['photos']


def searched(answer):
    return answer['crop_suggestions']['complete'] and not answer['not_searched']


def measured():
    """{the name of a photo: the steps of Finish that were saved for it}."""
    with open_store() as store:
        rows = store._query("SELECT photo.name, measurement.step FROM photo JOIN measurement "
                            "USING (identity) WHERE step LIKE 'faces%' OR step LIKE 'bodies%'")
    return {name: {step for other, step in rows if other == name} for name, _ in rows}


def test_only_the_top_n_is_searched(folder, client, model, body_model):
    top = up_to_rank(client, folder, topn=2)
    answer = start(client, 'finish', folder, suggest_crops=True, suggest_brighter=True)
    assert set(measured()) == set(names(top)) and model.calls == 2
    assert body_model.calls == len(marks(answer)) == len({'far1.png', 'far2.png'} & set(names(top)))
    assert searched(answer) and answer['brighter_suggestions']['complete']
    assert ' in 2 photos' in answer['status']


def test_photos_that_are_new_in_the_top_n(folder, client, model, body_model):
    up_to_rank(client, folder, topn=2)
    first = start(client, 'finish', folder, suggest_crops=True)
    assert searched(first) and searched(choose(client, topn=1))
    more = choose(client, topn=4)
    assert marks(more) == marks(first) and not searched(more)       # what was found stays
    assert 'for crops in all of these photos yet. Press Start' in more['not_searched']
    assert model.calls == 2
    more = start(client, 'finish', folder)
    assert set(marks(more)) == {'far1.png', 'far2.png'} and searched(more)
    assert model.calls == 4 and body_model.calls == 2               # only the new ones
    assert searched(choose(client, topn=2)) and searched(choose(client, topn=4))


def test_removed_photos_and_the_search(folder, client, model):
    top = names(up_to_rank(client, folder, topn=2))
    start(client, 'finish', folder, suggest_crops=True)
    # Nobody takes the place of a photo removed in Finish, but in Rank the next one does.
    assert searched(client.post('/api/decision', json={'path': str(folder / top[0]), 'step': 'finish', 'choice': 'removed'}).json)
    assert searched(client.post('/api/decision', json={'restore': True}).json)
    page = client.post('/api/decision', json={'path': str(folder / top[0]), 'step': 'rank', 'choice': 'removed'}).json
    assert not searched(page) and len(page['photos']) == 2 and model.calls == 2
    assert searched(start(client, 'finish', folder)) and model.calls == 3
    assert searched(client.post('/api/decision', json={'restore': True}).json)


def test_other_weights_and_the_search(folder, client, model):
    first = names(up_to_rank(client, folder, topn=1))
    start(client, 'finish', folder, suggest_crops=True)
    for weight in ('composition', 'technical', 'sharpness', 'color', 'aesthetic'):
        page = choose(client, weights={w: 50 if w == weight else 0 for w in (
            'composition', 'technical', 'sharpness', 'color', 'aesthetic')})
        assert searched(page) == (names(page) == first)
        if names(page) != first:
            assert searched(start(client, 'finish', folder)) and model.calls == 2
            return
    pytest.fail('every weight selects the same photo, so this tests nothing')


def test_the_search_is_for_the_selection_in_its_request(folder, client, model):
    """The page sends the weights and N along: its request that changes them can still be on
    its way."""
    first = names(up_to_rank(client, folder, topn=1))
    for weight in ('composition', 'technical', 'sharpness', 'color', 'aesthetic'):
        weights = {w: 50 if w == weight else 0 for w in (
            'composition', 'technical', 'sharpness', 'color', 'aesthetic')}
        best = names(choose(client, weights=weights))
        choose(client, weights=DEFAULT_WEIGHTS)
        if best != first:
            break
    else:
        pytest.fail('every weight selects the same photo, so this tests nothing')
    assert names(start(client, 'rank', folder, weights=weights)) == best    # the same for Rank
    choose(client, weights=DEFAULT_WEIGHTS)
    answer = start(client, 'finish', folder, suggest_crops=True, weights=weights)
    assert names(answer) == best and set(measured()) == set(best) and searched(answer)
    answer = start(client, 'finish', folder, topn=3)
    assert len(names(answer)) == 3 and names(answer)[0] == best[0]  # still with these weights
    assert set(measured()) == set(names(answer)) and searched(answer) and model.calls == 3


def test_the_top_n_changes_during_the_search(folder, client, held, body_model):
    """The search goes on with the photos from when it started, and only counts for those."""
    top = names(up_to_rank(client, folder, topn=3))
    assert {'far1.png', 'far2.png'} & set(top)                      # or no body is looked for
    client.post('/api/run/finish', json={'folder': str(folder), 'suggest_crops': True})
    reached, go_on = held
    assert reached.wait(30)
    choose(client, topn=4)
    go_on.set()
    wait_until_done(client, 'finish')
    answer = client.get('/api/progress/finish').json
    assert len(answer['photos']) == 4 and not searched(answer)
    assert ' in 3 photos' in answer['status'] and searched(choose(client, topn=3))


def test_a_stopped_search_does_not_count_for_the_others(folder, client, monkeypatch, model,
                                                        one_at_a_time):
    up_to_rank(client, folder, topn=1)
    assert searched(start(client, 'finish', folder, suggest_crops=True))
    choose(client, topn=4)
    say = web_steps._say

    def stop(s, text):
        say(s, text)
        s['cancel'] = '(3/4)' in text
    monkeypatch.setattr(web_steps, '_say', stop)
    stopped = start(client, 'finish', folder)
    assert stopped['status'].startswith('Stopped') and not searched(stopped)
    assert searched(choose(client, topn=1)) and model.calls == 3
    monkeypatch.setattr(web_steps, '_say', say)
    choose(client, topn=4)
    assert searched(start(client, 'finish', folder)) and model.calls == 4


# --------------------------------------------------------------- the time that is left

class Clock:
    """Instead of the module `time`: it only goes on when something is measured."""

    def __init__(self):
        self.now = 1000.0

    def __getattr__(self, name):
        return getattr(time, name)

    def time(self):
        return self.now

    def slow(self, seconds, function):
        def later(*how):
            self.now += seconds
            return function(*how)
        return later


@pytest.fixture
def times(monkeypatch, model, body_model, one_at_a_time):
    """Finding faces takes 2 seconds, measuring how light they are 10, and finding bodies 30.
    Returns what the page says about the remaining time: (the step, its photo, the time)."""
    clock, said, say = Clock(), [], web_steps._say

    def note(s, text):
        if s is app.state['finish'] and '/' in text.split(' · ')[0]:
            what, place = text.split(' · ')[0].rsplit(' (', 1)
            said.append((what.split()[2], place[:-1],
                         text.split(' · ETA ')[1] if ' · ETA ' in text else None))
        say(s, text)
    monkeypatch.setattr(web_steps, 'time', clock)
    monkeypatch.setattr(web_steps, '_say', note)
    monkeypatch.setattr(models, 'load', lambda entry: (
        clock.slow(30, body_model) if entry is bodies.CURRENT else clock.slow(2, model)))
    monkeypatch.setattr(faces, 'upright_in_srgb', clock.slow(10, faces.upright_in_srgb))
    return said


@pytest.fixture
def near(tmp_path, body_model):
    """Four photos with faces that are large enough to compare."""
    folder = tmp_path / 'near'
    for i in range(4):
        distant_photo(folder / f'{i}.png', 'blue', seed=i, size=(700, 300), start=300)
    return folder


def test_the_remaining_time(near, client, times):
    up_to_rank(client, near)
    start(client, 'finish', near, suggest_brighter=True)
    # All photos need another look, which counts as half of the first one.
    assert times[:4] == [('faces', '1/4', None), ('faces', '2/4', '10s'),
                         ('faces', '3/4', '8s'), ('faces', '4/4', '6s')]
    # Then the pace follows what is measured now.
    assert [photo for _, photo, _ in times[4:]] == ['1/4', '2/4', '3/4', '4/4']
    left = [int(eta[:-1]) for *_, eta in times[4:]]
    assert left == [int(2 * 2), int(28 / 5 * 1.5), int(48 / 6 * 1), int(68 / 7 * 0.5)]


def test_saved_faces_do_not_make_the_remaining_time_shorter(near, client, times):
    up_to_rank(client, near)
    start(client, 'finish', near, suggest_crops=True)               # only finds the faces
    times.clear()
    start(client, 'finish', near, suggest_crops=False, suggest_brighter=True)
    assert [eta for step, _, eta in times if step == 'faces'] == [None] * 4
    assert [eta for step, _, eta in times if step != 'faces'] == [None, '30s', '20s', '10s']


def test_the_remaining_time_is_for_the_new_photos(near, client, times):
    up_to_rank(client, near, topn=2)
    start(client, 'finish', near, suggest_brighter=True)
    choose(client, topn=4)
    times.clear()
    start(client, 'finish', near)
    # Two are new. The first one took 2 seconds, and one first look and two others are left.
    assert times[:4] == [('faces', '1/4', None), ('faces', '2/4', None), ('faces', '3/4', None),
                         ('faces', '4/4', '4s')]
    # The third one took 10 seconds, as much as a first look of 20: (2 + 2 + 20) / 3 * 0.5.
    assert [eta for *_, eta in times[4:]] == ['2s', '2s', '2s', '4s']


def test_the_remaining_time_with_both_kinds(folder, client, times):
    """The two photos with distant people are looked at twice more, and one other once."""
    up_to_rank(client, folder)
    start(client, 'finish', folder, suggest_crops=True, suggest_brighter=True)
    steps = [step for step, *_ in times]
    assert steps.count('faces') == 4 and steps.count('crops') == 2
    assert times[-1][1] == '2/2' and times[-1][2] is not None


def test_the_remaining_time_of_the_first_kind_includes_the_second(tmp_path, client, times):
    """All four photos are looked at twice more, and each time counts as half of the first one."""
    folder = tmp_path / 'far'
    for i in range(4):
        distant_photo(folder / f'{i}.png', 'red', seed=i)
    up_to_rank(client, folder)
    start(client, 'finish', folder, suggest_crops=True, suggest_brighter=True)
    left = [(step, int(eta[:-1])) for step, _, eta in times[4:]]
    assert left == [('brighter', int(2 * 4)), ('brighter', int(28 / 5 * 3.5)),
                    ('brighter', int(48 / 6 * 3)), ('brighter', int(68 / 7 * 2.5)),
                    ('crops', int(88 / 8 * 2)), ('crops', int(148 / 9 * 1.5)),
                    ('crops', int(208 / 10 * 1)), ('crops', int(268 / 11 * 0.5))]


def test_no_remaining_time_until_there_is_a_pace():
    pace = web_steps._Pace(at_once=3)
    for look in (1, 0, 1, 1):
        pace.next(look)
        assert pace.eta(100) == ''
    pace.next(1)
    assert pace.eta(0) == ' · ETA 0s' and pace.done == 3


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
    wait_until_done(client, 'finish')
    assert photo(client.get('/api/progress/finish').json, 'far1.png')['cropped']


# ------------------------------------------------------------------------- refusing it

def test_it_needs_a_ranking(folder, client, model, body_model):
    assert refusal(client, folder) == 'Rank this folder first'
    start(client, 'cull', folder)
    assert refusal(client, folder) == 'Rank this folder first'
    assert model.calls == body_model.calls == 0 and app.state['finish'] == session._blank()


def test_another_folder(folder, client, tmp_path, model, body_model):
    save(tmp_path / 'other' / 'one.png', scene(1))
    up_to_rank(client, folder)
    assert refusal(client, tmp_path / 'other') == 'Rank this folder first'
    assert app.state['folder'] == str(folder) and system.load_recents() == [str(folder)]
    assert model.calls == body_model.calls == 0 and app.state['finish'] == session._blank()


def test_nothing_is_switched_on(folder, client, model, body_model):
    up_to_rank(client, folder)
    assert 'Switch on' in refusal(client, folder, suggest_crops=False)
    assert model.calls == body_model.calls == 0 and app.state['finish'] == session._blank()


def test_while_the_search_is_running(folder, client, held, body_model):
    up_to_rank(client, folder)
    client.post('/api/run/finish', json={'folder': str(folder), 'suggest_crops': True})
    # At once, whether or not it has begun.
    assert 'still running' in refusal(client, folder, status=409)
    held[1].set()
    wait_until_done(client, 'finish')
    assert body_model.calls == 2


def test_while_rank_is_running(folder, client, monkeypatch, body_model, in_worker):
    up_to_rank(client, folder)
    go_on, run = threading.Event(), web_steps.run_rank

    @in_worker
    def late(*options):
        assert go_on.wait(30)
        run(*options)
    monkeypatch.setattr(web_steps, 'run_rank', late)
    client.post('/api/run/rank', json={'folder': str(folder)})
    assert 'still running' in refusal(client, folder, status=409)
    go_on.set()
    wait_until_done(client, 'rank')
    assert body_model.calls == 0 and app.state['finish'] == session._blank()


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
    assert model.calls == body_model.calls == 0 and app.state['finish'] == session._blank()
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
    """Another folder can only be ranked after the search. If it has a photo of the same name,
    what was found is not used for that one."""
    up_to_rank(client, folder)
    client.post('/api/run/finish', json={'folder': str(folder), 'suggest_crops': True})
    reached, go_on = held
    assert reached.wait(30)
    save(tmp_path / 'other' / 'far1.png', scene(1))
    refused = client.post('/api/run/rank', json={'folder': str(tmp_path / 'other')})
    assert refused.status_code == 409 and refused.json['folder'] == str(folder)
    go_on.set()
    assert 'far1.png' in marks(wait_until_done(client, 'finish'))
    ranked = start(client, 'rank', tmp_path / 'other')
    answer = client.get('/api/progress/finish').json
    assert names(answer) == ['far1.png'] and answer['photos'] == ranked['photos']
    assert marks(answer) == {} and not answer['crop_suggestions']['complete']


# ------------------------------------------------------------------- what Rank says about it

@pytest.mark.parametrize('covering', [False, True])
def test_the_progress_of_rank(folder, client, monkeypatch, covering):
    """Four photos to score, and with People Coverage twice as many steps for faces. Before
    that it reads when they were taken, which is not part of the progress."""
    said, say = [], web_steps._say
    monkeypatch.setattr(web_steps, '_say', lambda s, text: (
        said.append((s['progress'], text)) if s is app.state['rank'] else None) or say(s, text))
    answer = up_to_rank(client, folder, suggest_crops=True, people_coverage=covering)
    dates_read, said = said[:4], said[4:]
    assert all(progress == 0 and text.startswith('Reading when the photos were taken')
               for progress, text in dates_read)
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
    return client.post('/api/decision', json={'path': path, 'step': step, 'choice': 'removed'}).json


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
    page = client.post('/api/decision', json={'restore': True}).json
    assert paths(page) == best[:4] and (page['removed'], page['taken_out']) == (0, 0)


def test_rank_again_fills_the_selection(folder, client):
    """Without the removed photos, which stay removed."""
    best = paths(up_to_rank(client, folder, topn=5))
    top = paths(client.post('/api/weights', json={'topn': 3}).json)
    remove(client, top[1], 'rank')
    page = remove(client, top[0], 'finish')
    assert paths(page) == [best[2], best[3]] and (page['removed'], page['taken_out']) == (2, 1)
    page = start(client, 'rank', folder, topn=3)
    assert paths(page) == best[2:5] and (page['removed'], page['taken_out']) == (2, 0)
    page = client.post('/api/decision', json={'restore': True}).json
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
        client.post('/api/decision', json={'restore': True})
    for path in paths(page):
        after = remove(client, path, 'finish')
    assert after['photos'] == [] and after['coverage']['covered'] == 0
    assert len(after['coverage']['missing']) == seen > 0


# ------------------------------------------------------------- a Rank that ended early

def test_a_rank_that_was_stopped_says_so(folder, client, monkeypatch, one_at_a_time):
    """After two of four photos. Finish could export those as if they were the best."""
    say, asked = web_steps._say, []

    def stop_at_the_third(s, text):
        say(s, text)
        if text.startswith('Ranking'):
            asked.append(client.get('/api/progress/rank').json['only_scored'])
            s['cancel'] = len(asked) == 2
    monkeypatch.setattr(web_steps, '_say', stop_at_the_third)
    stopped = start(client, 'rank', folder)
    assert len(stopped['photos']) == 2 and stopped['status'].startswith('Stopped')
    assert stopped['only_scored'] == {'scored': 2, 'total': 4}
    assert client.get('/api/progress/finish').json['only_scored'] == stopped['only_scored']
    assert asked == [None, None]             # while it runs, the progress says it

    monkeypatch.setattr(web_steps, '_say', say)
    complete = start(client, 'rank', folder)
    assert len(complete['photos']) == 4 and complete['only_scored'] is None


def test_the_selection_is_final_before_the_photos_that_are_left_out(folder, client,
                                                                    monkeypatch):
    """Stopping while Rank scores those leaves nothing out of the TOP N."""
    start(client, 'cull', folder)
    client.post('/api/toggle-status', json={'path': str(folder / 'near.png'), 'tier': 'blurry'})
    say = web_steps._say

    def stop(s, text):
        say(s, text)
        s['cancel'] = s['cancel'] or 'also scoring' in text
    monkeypatch.setattr(web_steps, '_say', stop)
    page = start(client, 'rank', folder)
    assert len(page['photos']) > 0 and page['only_scored'] is None


def test_each_photo_says_when_it_was_taken(tmp_path, client, monkeypatch):
    """For the order by date in Finish. Rank reads the dates when it starts, and no answer
    afterwards opens a file for them. A photo without a date says so."""
    folder = tmp_path / 'dated'
    save(folder / 'late.jpg', scene(1), taken='2024:06:02 09:30:00')
    save(folder / 'early.jpg', scene(2), taken='2024:06:01 18:05:10')
    save(folder / 'undated.jpg', scene(3))
    taken = {'late.jpg': '2024-06-02T09:30:00', 'early.jpg': '2024-06-01T18:05:10',
             'undated.jpg': None}
    page = start(client, 'rank', folder)
    assert {p['name']: p['taken'] for p in page['photos']} == taken
    monkeypatch.setattr(dates, 'read', None)
    for answer in (client.get('/api/progress/finish').json, choose(client, topn=2)):
        assert {p['name']: p['taken'] for p in answer['photos']} == {
            p['name']: taken[p['name']] for p in answer['photos']}
    assert [p['rank'] for p in answer['photos']] == [1, 2]
