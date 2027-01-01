"""What the app says it holds: GET /api/state. The fields and their kinds are in test_answers.py."""

import copy

import pytest
from helpers import save, scene
from page_helpers import choose, names, start, wait_until_done

from curator import faces
from curator.pipeline import DEFAULT_WEIGHTS

DEFAULTS = {'weights': DEFAULT_WEIGHTS, 'topn': 50, 'people_coverage': False,
            'suggest_crops': False, 'suggest_brighter': False}


@pytest.fixture
def folder(tmp_path):
    for seed in range(4):
        save(tmp_path / 'photos' / f'{seed}.png', scene(seed, (400, 300)))
    return tmp_path / 'photos'


@pytest.fixture
def other(tmp_path):
    save(tmp_path / 'other' / 'x.png', scene(9, (400, 300)))
    return tmp_path / 'other'


def held(client):
    response = client.get('/api/state')
    assert response.status_code == 200
    return response.json


def test_before_anything_was_done(client):
    assert held(client) == {
        'folder': None, 'running': None, 'running_folder': None, 'ranked_folder': None,
        'options': {**DEFAULTS, 'alike': faces.CURRENT.alike}}


def test_while_a_step_runs_and_after_it(folder, client, threads):
    threads.hold()
    assert client.post('/api/run/cull', json={'folder': str(folder)}).json == {'ok': True}
    answer = held(client)
    assert (answer['running'], answer['running_folder']) == ('cull', str(folder))
    threads.release()
    assert wait_until_done(client, 'cull')['outcome'] == 'finished'
    answer = held(client)
    assert (answer['running'], answer['running_folder']) == (None, None)
    assert (answer['folder'], answer['ranked_folder']) == (str(folder), None)


def test_a_refused_start_changes_nothing(folder, other, client, threads):
    threads.hold()
    assert client.post('/api/run/cull', json={'folder': str(folder)}).json == {'ok': True}
    before = held(client)
    response = client.post('/api/run/rank', json={
        'folder': str(other), 'topn': 7, 'suggest_crops': True})
    assert response.status_code == 409
    assert held(client) == before


def test_after_rank(folder, client, model):
    weights = {**DEFAULT_WEIGHTS, 'color': 40}
    start(client, 'rank', folder, topn=20, people_coverage=False, weights=weights)
    answer = held(client)
    assert (answer['folder'], answer['ranked_folder']) == (str(folder), str(folder))
    assert answer['options'] == {**DEFAULTS, 'topn': 20, 'weights': weights,
                                 'alike': faces.CURRENT.alike}
    changed = {'weights': {**weights, 'color': 3}, 'topn': 2, 'people_coverage': True,
               'suggest_crops': True, 'suggest_brighter': True,
               'alike': faces.CURRENT.alike_range[1]}
    choose(client, **changed)
    assert held(client)['options'] == changed


def test_another_folder_was_chosen(folder, other, client, app, monkeypatch):
    start(client, 'rank', folder)
    monkeypatch.setattr(app, 'native_folder_dialog', lambda *how, **options: str(other))
    assert client.post('/api/browse').json == {'folder': str(other)}
    answer = held(client)
    assert (answer['folder'], answer['ranked_folder']) == (str(other), str(folder))


def test_the_folder_of_a_step_is_not_the_chosen_one(folder, other, client, app, threads,
                                                    monkeypatch):
    threads.hold()
    assert client.post('/api/run/cull', json={'folder': str(folder)}).json == {'ok': True}
    monkeypatch.setattr(app, 'native_folder_dialog', lambda *how, **options: str(other))
    client.post('/api/browse')
    answer = held(client)
    assert (answer['folder'], answer['running_folder']) == (str(other), str(folder))


@pytest.mark.parametrize('step', ['cull', 'dedup'])
def test_a_ranking_from_before_the_last_cull_or_dedup(step, folder, client, threads):
    """The window that started the step stops showing the ranking, so a loaded one doesn't show it."""
    ranked = start(client, 'rank', folder)
    threads.hold()
    assert client.post(f'/api/run/{step}', json={'folder': str(folder)}).json == {'ok': True}
    assert held(client)['ranked_folder'] is None              # from the start on
    threads.release()
    wait_until_done(client, step)
    assert held(client)['ranked_folder'] is None
    assert client.get('/api/progress/rank').json == ranked    # which the app still has
    start(client, 'rank', folder)
    assert held(client)['ranked_folder'] == str(folder)


def test_what_does_not_replace_a_ranking(folder, other, client, model):
    """A step for another folder, a start that is refused, and the steps that come after Rank."""
    start(client, 'rank', folder, suggest_brighter=True)
    for step in ('cull', 'dedup'):
        start(client, step, other)
        refused = client.post(f'/api/run/{step}', json={'folder': str(folder), 'start': 'no date'})
        assert refused.status_code == 400
    start(client, 'people', folder)
    start(client, 'finish', folder)
    assert held(client)['ranked_folder'] == str(folder)


def test_asking_changes_nothing(folder, client, app):
    start(client, 'rank', folder)
    ranked = client.get('/api/progress/rank').json
    for name, step in (('0.png', 'rank'), ('1.png', 'finish')):
        client.post('/api/exclude', json={'path': str(folder / name), 'step': step})
    before = copy.deepcopy(app.state)
    assert held(client) == held(client) == held(client)
    assert app.state == before
    left = client.get('/api/progress/rank').json
    assert (left['removed'], left['taken_out']) == (2, 1)
    assert set(names(ranked)) - set(names(left)) == {'0.png', '1.png'}


def test_no_option_is_forgotten(client, app):
    """The options are the ones that a request can change. An option that the app learns to hold
    has to be in the answer too, or a loaded page would lose it."""
    read = []

    class Request(dict):
        def get(self, name, default=None):
            read.append(name)
            return super().get(name, default)

        def __contains__(self, name):
            read.append(name)
            return super().__contains__(name)
    assert app._take_options(Request()) is None
    assert set(held(client)['options']) == set(read)


def test_only_asking(client):
    assert client.post('/api/state').status_code == 405
