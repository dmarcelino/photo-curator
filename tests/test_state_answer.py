"""What the app says it holds: GET /api/state. The fields and their kinds are in test_answers.py."""

import copy
import threading

import pytest
from helpers import save, scene
from page_helpers import choose, names, start, wait_until_done
from step_helpers import STEPS, prepare, session

from curator import faces, models
from curator.pipeline import DEFAULT_WEIGHTS, SETTINGS
from web import session as web_session, steps, system

DEFAULTS = {'weights': DEFAULT_WEIGHTS, 'topn': 50, 'people_coverage': False,
            'suggest_crops': False, 'suggest_brighter': False, 'strictness': 1.0, 'adaptive': True,
            'rescue': True, 'similarity': 0.8, 'type': 'all', 'pairs': 'both'}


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
               'alike': faces.CURRENT.alike_range[1], 'strictness': 1.3, 'adaptive': False,
               'rescue': False, 'similarity': 0.9, 'type': 'ext:png', 'pairs': 'jpg'}
    choose(client, **changed)
    assert held(client)['options'] == changed


def test_the_settings_of_cull_and_dedup(folder, client):
    start(client, 'cull', folder, strictness=1.3, rescue=False)
    start(client, 'dedup', folder, similarity=0.9, pairs='raw')
    assert held(client)['options'] == {
        **DEFAULTS, 'alike': faces.CURRENT.alike, 'strictness': 1.3, 'rescue': False,
        'similarity': 0.9, 'pairs': 'raw'}


def test_a_setting_that_was_changed_without_a_start(folder, client):
    choose(client, type='raw')
    assert held(client)['options'] == {**DEFAULTS, 'alike': faces.CURRENT.alike, 'type': 'raw'}
    # A step uses what the app holds, if its request doesn't say anything else.
    assert start(client, 'dedup', folder)['status'] == 'No RAW images to dedup'
    assert len(start(client, 'dedup', folder, type='all')['photos']) == 4


def test_cull_uses_the_held_strictness(folder, client, monkeypatch):
    """Also if a request has the name that it had before."""
    used, analysis = [], steps.Analysis
    monkeypatch.setattr(steps, 'Analysis', lambda store, folder, settings, **how: (
        used.append(settings) or analysis(store, folder, settings, **how)))
    choose(client, strictness=1.3)
    start(client, 'cull', folder, opt=0.6, topn=20)
    assert used[0].strictness == 1.3 and held(client)['options']['topn'] == 20


@pytest.mark.parametrize('asked', [{'topn': 7}, {'weights': {'sharpness': 50}}, {}])
def test_what_a_request_does_not_name_stays(client, asked):
    choose(client, strictness=1.3, weights={'color': 40})
    before = held(client)['options']
    choose(client, **asked)
    weights = {**before['weights'], **asked.get('weights', {})}
    assert weights['color'] == 40
    assert held(client)['options'] == {**before, **asked, 'weights': weights}


def test_the_answer_to_a_change_has_all_options(client):
    """So a window that asks for the ranking sees what another one changed."""
    choose(client, strictness=1.3, weights={'color': 40})
    for asked in {}, {'topn': 7}, {'weights': {'sharpness': 50}}:
        before = held(client)['options']
        answer = choose(client, **asked)
        assert answer['options'] == held(client)['options']
        assert (answer['options'] == before) == (not asked)


def test_a_refused_search_and_a_missing_model(folder, client, app, monkeypatch):
    """A search that can't start keeps the settings as they were. If a model is missing, the app
    has those of the request, also the switch, so that the page can say what is missing."""
    before = held(client)
    refused = client.post('/api/run/finish', json={
        'folder': str(folder), 'suggest_crops': True, 'weights': {'color': 40}})
    assert refused.json == {'error': 'Rank this folder first'} and held(client) == before
    monkeypatch.setattr(models, 'is_installed', lambda entry: False)
    refused = client.post('/api/run/rank', json={
        'folder': str(folder), 'people_coverage': True, 'topn': 7})
    assert refused.status_code == 400 and 'not installed' in refused.json['error']
    assert held(client) == {**before, 'folder': str(folder), 'options': {
        **before['options'], 'people_coverage': True, 'topn': 7}}


@pytest.mark.parametrize('step', ['cull', 'dedup', 'rank', 'people'])
def test_a_start_that_is_refused_for_its_dates(step, folder, other, client, app, model):
    """The dates are looked at before anything of the request is remembered."""
    start(client, 'rank', folder)
    before = session(app)
    refused = client.post(f'/api/run/{step}', json={
        'folder': str(other), 'start': 'yesterday', 'topn': 7, 'strictness': 1.3})
    assert refused.status_code == 400 and 'not a date' in refused.json['error']
    assert session(app) == before


@pytest.mark.parametrize('step', STEPS)
def test_a_running_step_keeps_the_settings_it_started_with(step, folder, client, body_model,
                                                           threads, monkeypatch):
    used, analysis = [], steps.Analysis
    prepare(client, step, folder)
    monkeypatch.setattr(steps, 'Analysis', lambda store, folder, settings, **how: (
        used.append(settings) or analysis(store, folder, settings, **how)))
    threads.hold()
    asked = {'folder': str(folder), 'strictness': 1.3, 'similarity': 0.9, 'suggest_brighter': True}
    assert client.post(f'/api/run/{step}', json=asked).json == {'ok': True}
    choose(client, strictness=0.7, similarity=0.6)
    threads.release()
    assert wait_until_done(client, step)['outcome'] == 'finished'
    assert [(settings.strictness, settings.similarity) for settings in used] == [(1.3, 0.9)]
    options = held(client)['options']
    assert (options['strictness'], options['similarity']) == (0.7, 0.6)


def test_two_changes_at_once_are_both_kept(client, app, monkeypatch):
    """The second request begins while the first one has read the settings but not put them back."""
    check, inside, second = web_session.changed, [], threading.Thread(
        target=lambda: steps._put_options({'topn': 7}))

    def then_the_second(held, asked):
        result = check(held, asked)
        if not inside:
            inside.append(1)
            second.start()
            second.join(0.3)                 # in vain if it has to wait for the first one
        return result
    monkeypatch.setattr(web_session, 'changed', then_the_second)
    steps._put_options({'strictness': 1.3})
    second.join(30)
    assert (app.state['settings'].top, app.state['settings'].strictness) == (7, 1.3)


def test_another_folder_was_chosen(folder, other, client, monkeypatch):
    start(client, 'rank', folder)
    monkeypatch.setattr(system, 'native_folder_dialog', lambda *how, **options: str(other))
    assert client.post('/api/browse').json == {'folder': str(other)}
    answer = held(client)
    assert (answer['folder'], answer['ranked_folder']) == (str(other), str(folder))


def test_the_folder_of_a_step_is_not_the_chosen_one(folder, other, client, threads,
                                                    monkeypatch):
    threads.hold()
    assert client.post('/api/run/cull', json={'folder': str(folder)}).json == {'ok': True}
    monkeypatch.setattr(system, 'native_folder_dialog', lambda *how, **options: str(other))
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
        client.post('/api/decision', json={'path': str(folder / name), 'step': step, 'choice': 'removed'})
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
    assert web_session._take_options(Request()) == (app.state['settings'], None)
    assert set(held(client)['options']) == set(read) == {s.in_request for s in SETTINGS.values()}


def test_only_asking(client):
    assert client.post('/api/state').status_code == 405
