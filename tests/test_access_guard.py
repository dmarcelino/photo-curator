"""Only the app's own page may use the server, and only for chosen folders."""

import json
import re

import pytest
from helpers import save, scene

from curator import paths

FILE_ROUTES = ('/api/image', '/api/thumb', '/api/exif')


@pytest.fixture
def folder(tmp_path, app):
    folder = tmp_path / 'photos'
    save(folder / 'mine.jpg', scene(1))
    app.state['folder'] = str(folder)
    return folder


@pytest.fixture
def outside(tmp_path):
    return save(tmp_path / 'private' / 'secret.jpg', scene(2))


def statuses(client, path):
    return {client.get(route, query_string={'path': str(path)}).status_code
            for route in FILE_ROUTES}


@pytest.mark.parametrize('host, status', [
    ('127.0.0.1:{port}', 200), ('localhost:{port}', 200), ('LOCALHOST:{port}', 200),
    ('evil.example', 403), ('evil.example:{port}', 403), ('127.0.0.1.evil.example', 403),
    ('127.0.0.1:1', 403), ('192.168.1.10:{port}', 403),
])
def test_host(client, app, host, status):
    headers = {'Host': host.format(port=app.PORT)}
    assert client.get('/', headers=headers).status_code == status


@pytest.mark.parametrize('origin, status', [
    ('http://127.0.0.1:{port}', 200), ('http://localhost:{port}', 200),
    ('HTTP://LOCALHOST:{port}', 200), ('http://localhost:80', 403),
    ('https://evil.example', 403), ('https://evil.example:{port}', 403),
    ('http://localhost.evil.example', 403), ('http://localhost:{port}.evil.example', 403),
    ('http://localhost:{port}@evil.example', 403), ('http://[', 403), ('localhost:{port}', 403),
    ('null', 403),
])
def test_origin(client, app, origin, status):
    before = app.state['topn']
    response = client.post('/api/weights', json={'topn': before + 1},
                           headers={'Origin': origin.format(port=app.PORT)})
    assert response.status_code == status
    assert app.state['topn'] == before + (status == 200)


def test_photos_in_the_chosen_folder_are_served(client, folder):
    assert statuses(client, folder / 'mine.jpg') == {200}


def test_photos_in_a_recent_folder_are_served(client, app, folder, outside):
    paths.recents_file().write_text(json.dumps([str(outside.parent)]))
    assert statuses(client, outside) == {200}


def test_photos_elsewhere_are_refused(client, folder, outside):
    assert statuses(client, outside) == {404}


def test_nothing_is_served_before_a_folder_is_chosen(client, outside):
    assert statuses(client, outside) == {404}


def test_dot_dot_cannot_escape(client, folder, outside):
    assert statuses(client, f'{folder}/../private/secret.jpg') == {404}


def test_a_folder_with_a_similar_name_is_refused(client, folder):
    lookalike = save(folder.with_name('photos-evil') / 'x.jpg', scene(3))
    assert statuses(client, lookalike) == {404}


def test_a_symlink_cannot_escape(client, folder, outside):
    link = folder / 'link.jpg'
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip('this system does not allow creating symlinks')
    assert statuses(client, link) == {404}


@pytest.mark.parametrize('name', ['notes.txt', '.env', 'photo.jpg.txt'])
def test_other_file_types_are_refused(client, folder, name):
    (folder / name).write_text('private')
    assert statuses(client, folder / name) == {404}


def test_missing_paths_are_refused(client, folder):
    assert statuses(client, '') == statuses(client, folder) == {404}
    assert statuses(client, folder / 'gone.jpg') == {404}


def test_security_headers(client):
    headers = client.get('/').headers
    assert headers['X-Content-Type-Options'] == 'nosniff'
    assert headers['X-Frame-Options'] == 'DENY'


# --------------------------------------------------------------------- offline

def test_the_security_policy_allows_only_the_app_itself(client):
    policy = client.get('/').headers['Content-Security-Policy']
    directives = dict(d.strip().split(' ', 1) for d in policy.split(';'))
    assert directives == {'default-src': "'self'", 'img-src': "'self' data: blob:",
                          'style-src': "'self' 'unsafe-inline'",
                          'script-src': "'self' 'unsafe-inline'"}


def test_the_page_contains_no_external_url(client):
    page = client.get('/').get_data(as_text=True)
    assert re.findall(r'(?:https?|wss?):|["\'(`]//', page) == []


def test_the_map_files_are_gone(client):
    assert client.get('/vendor/map.js').status_code == 404
