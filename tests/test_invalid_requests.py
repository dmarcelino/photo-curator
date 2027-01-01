"""Values that the command line refuses, sent to the page's server."""

import pytest
from helpers import save, scene
from step_helpers import KnownDefect, contract, session

NAN = float('nan')

# (route, what is wrong in the request, by the name of the test)
REFUSED = {
    **{f'{step}: a folder that does not exist': (f'/api/run/{step}', {'folder': 'missing'})
       for step in ('cull', 'dedup', 'rank', 'people')},
    **{f'{step}: no folder': (f'/api/run/{step}', {'folder': ''})
       for step in ('cull', 'dedup', 'rank', 'people')},
}
STILL_USED = {
    # With another setting that is valid: it must not be used either.
    **{f'{route}: topn {topn}': (route, {'topn': topn, 'weights': {'sharpness': 50}})
       for route in ('/api/weights', '/api/run/rank') for topn in (-1, 100000, 'x')},
    **{f'{route}: a weight of nan': (route, {'topn': 7, 'weights': {'sharpness': NAN}})
       for route in ('/api/weights', '/api/run/rank')},
    # A later change replaces `opt` by a setting with a name. Then the request here has to use that name:
    # removing the marker xfail is not enough.
    **{f'strictness {value}': ('/api/run/cull', {'opt': value}) for value in (99, -3, 0)},
    **{f'{step}: file type nonsense': (f'/api/run/{step}', {'ftype': 'nonsense'})
       for step in ('dedup', 'rank')},
}


@pytest.fixture
def send(tmp_path, client, app, model, monkeypatch, threads):
    """Send a request with something wrong in it, and check that it is refused and changes
    nothing."""
    save(tmp_path / 'photos' / 'a.jpg', scene(1, (400, 300)))
    (tmp_path / 'empty').mkdir()
    monkeypatch.chdir(tmp_path / 'empty')    # what the app takes for the folder if there is none

    def check(route, wrong):
        body = {'folder': 'photos', **wrong}
        body['folder'] = body['folder'] and str(tmp_path / body['folder'])
        before = session(app)
        threads.hold()                       # so that what a step changes comes later
        response = client.post(route, json=body)
        with contract():
            assert 400 <= response.status_code < 500
            assert response.is_json and response.json['error']
            assert session(app) == before
    return check


@pytest.mark.parametrize('route, wrong', REFUSED.values(), ids=REFUSED)
def test_an_invalid_request_changes_nothing(send, route, wrong):
    send(route, wrong)


@pytest.mark.xfail(strict=True, raises=KnownDefect, reason=(
    'the server uses values that the command line refuses'))
@pytest.mark.parametrize('route, wrong', STILL_USED.values(), ids=STILL_USED)
def test_an_invalid_value_changes_nothing(send, route, wrong):
    send(route, wrong)
