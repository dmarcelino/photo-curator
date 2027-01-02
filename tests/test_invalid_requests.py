"""Requests that the page's server refuses, and that the command line refuses the same values."""

import json

import pytest
from helpers import save, scene
from step_helpers import session

from curator.paths import data_folder

NAN = float('nan')

# (route, what is wrong in the request, by the name of the test)
INVALID = {
    **{f'{step}: a folder that does not exist': (f'/api/run/{step}', {'folder': 'missing'})
       for step in ('cull', 'dedup', 'rank', 'people')},
    **{f'{step}: no folder': (f'/api/run/{step}', {'folder': ''})
       for step in ('cull', 'dedup', 'rank', 'people')},
    # With another setting that is valid: it must not be used either.
    **{f'{route}: topn {topn}': (route, {'topn': topn, 'weights': {'sharpness': 50}})
       for route in ('/api/weights', '/api/run/rank') for topn in (-1, 100000, 'x')},
    **{f'{route}: a weight of nan': (route, {'topn': 7, 'weights': {'sharpness': NAN}})
       for route in ('/api/weights', '/api/run/rank')},
    **{f'strictness {value}': ('/api/run/cull', {'strictness': value}) for value in (99, -3, 0)},
    **{f'{step}: file type nonsense': (f'/api/run/{step}', {'type': 'nonsense'})
       for step in ('dedup', 'rank')},
    'similarity 0.96': ('/api/run/dedup', {'similarity': 0.96}),
    **{f'people coverage {value}': ('/api/run/rank', {'people_coverage': value})
       for value in (-1, 11, 2.5)},
    'people coverage as a switch': ('/api/weights', {'people_coverage': True}),
    'pairs neither': ('/api/run/dedup', {'pairs': 'neither'}),
    'a weight of 7.5': ('/api/weights', {'weights': {'sharpness': 7.5, 'color': 5}}),
    'weights without names': ('/api/weights', {'weights': [20], 'topn': 7}),
    'a switch that is a text': ('/api/run/cull', {'rescue': 'yes', 'adaptive': False}),
    # Whatever the step is. It doesn't use this setting, but would remember it.
    'finish: topn 0': ('/api/run/finish', {'topn': 0, 'suggest_crops': True}),
    **{f'an export with original names {value!r}': (
        '/api/export', {'profile': 'whatsapp-hd', 'original_names': value})
       for value in ('yes', 1, None)},
    'a decision that is none': ('/api/decision', {'path': 'photos/a.jpg', 'choice': 'kept'}),
}
OPTIONS = {'strictness': '--strictness', 'similarity': '--similarity', 'topn': '--top',
           'type': '--type', 'pairs': '--pairs', 'people_coverage': '--people-coverage'}


@pytest.fixture
def request_body(tmp_path, app, model, monkeypatch):
    """A function that makes the whole request. `model` lets Finish and People start."""
    save(tmp_path / 'photos' / 'a.jpg', scene(1, (400, 300)))
    (tmp_path / 'empty').mkdir()
    monkeypatch.chdir(tmp_path / 'empty')    # what the app takes for the folder if there is none

    def whole(wrong):
        body = {'folder': 'photos', **wrong}
        body['folder'] = body['folder'] and str(tmp_path / body['folder'])
        return body
    return whole


@pytest.mark.parametrize('route, wrong', INVALID.values(), ids=INVALID)
def test_an_invalid_request_changes_nothing(client, app, request_body, threads, route, wrong):
    before = session(app)
    threads.hold()                           # so that what a step changes comes later
    response = client.post(route, json=request_body(wrong))
    assert 400 <= response.status_code < 500
    assert response.is_json and response.json['error']
    assert session(app) == before


@pytest.mark.parametrize('route, wrong', INVALID.values(), ids=INVALID)
def test_the_same_answer_while_a_step_runs(client, app, request_body, threads, route, wrong):
    alone = client.post(route, json=request_body(wrong))
    threads.hold()
    assert client.post('/api/run/cull', json=request_body({})).json == {'ok': True}
    before = session(app)
    response = client.post(route, json=request_body(wrong))
    assert (response.status_code, response.json) == (400, alone.json)
    assert session(app) == before


@pytest.mark.parametrize('body', [['topn'], [], 'topn', 5, None], ids=repr)
@pytest.mark.parametrize('route', ['/api/weights', '/api/run/cull', '/api/dates', '/api/export',
                                   '/api/decision', '/api/toggle-status', '/api/people/ignore'])
def test_a_body_that_is_no_object(client, app, route, body):
    before = session(app)
    response = client.post(route, data=json.dumps(body), content_type='application/json')
    assert response.status_code == 400
    assert response.json == {'error': 'The request must be a JSON object'}
    assert session(app) == before


@pytest.mark.parametrize('wrong', [['a.jpg'], {'a': 'b'}, 5, True], ids=repr)
@pytest.mark.parametrize('route, name', [
    ('/api/decision', 'path'), ('/api/toggle-status', 'path'), ('/api/export', 'profile')])
def test_a_photo_or_a_profile_that_is_no_text(client, app, route, name, wrong):
    before = session(app)
    response = client.post(route, json={name: wrong})
    assert response.status_code == 400 and response.json['error']
    assert session(app) == before


def test_an_unknown_step_comes_first(client):
    assert client.post('/api/run/nope', json=['folder']).status_code == 404


def as_options(wrong):
    """The same as options of the command line, or None if it can't be said with them."""
    options = []
    for name, value in wrong.items():
        if name in OPTIONS:
            options += [OPTIONS[name], str(value)]
        elif name == 'weights' and isinstance(value, dict):
            options += [text for k, v in value.items() for text in ('--weight', f'{k}={v}')]
        else:
            return None
    return options


AS_OPTIONS = {' '.join(options): options for _, wrong in INVALID.values()
              if (options := as_options(wrong))}


@pytest.mark.parametrize('options', AS_OPTIONS.values(), ids=AS_OPTIONS)
def test_the_command_line_refuses_the_same_values(tmp_path, command, options):
    save(tmp_path / 'photos' / 'a.jpg', scene(1, (400, 300)))
    code, document, message = command(tmp_path / 'photos', *options)
    assert (code, document) == (2, None) and message
    assert not data_folder().exists()


@pytest.mark.parametrize('name, allowed, beyond', [
    ('strictness', 0.6, 0.55), ('strictness', 1.6, 1.65), ('similarity', 0.5, 0.45),
    ('similarity', 0.95, 1), ('topn', 1, 0), ('topn', 500, 501), ('weights', 0, -1),
    ('weights', 50, 51), ('people_coverage', 0, -1), ('people_coverage', 10, 11),
    ('type', 'ext:nef', 'ext:gif'), ('pairs', 'jpg', 'heic')])
def test_both_have_the_same_limits(tmp_path, client, command, name, allowed, beyond):
    for value, refused in (allowed, False), (beyond, True):
        asked = {name: {'color': value} if name == 'weights' else value}
        assert (client.post('/api/weights', json=asked).status_code == 400) == refused
        code, *_ = command(tmp_path, *as_options(asked))      # an empty folder ends with 1
        assert code == (2 if refused else 1)


def test_what_the_reason_says(tmp_path, client):
    """The sentences are in test_settings.py."""
    asked = {'weights': {'sharpness': 50}, 'topn': 100000}
    for route in ('/api/weights', '/api/run/cull'):
        response = client.post(route, json={'folder': str(tmp_path), **asked})
        assert response.json == {'error': 'TOP N must be a whole number from 1 to 500'}
