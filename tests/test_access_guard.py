"""Only the app's own page may use the server, and only for chosen folders."""

import json

import pytest
from helpers import save, scene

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
    ('http://127.0.0.1:5014', 200), ('http://localhost:5014', 200),
    ('https://evil.example', 403), ('http://localhost.evil.example', 403), ('null', 403),
])
def test_origin(client, app, origin, status):
    response = client.post('/api/set-auto', json={'step': 'dedup', 'enabled': True},
                           headers={'Origin': origin})
    assert response.status_code == status
    assert app.state['auto']['dedup'] is (status == 200)


def test_photos_in_the_chosen_folder_are_served(client, folder):
    assert statuses(client, folder / 'mine.jpg') == {200}


def test_photos_in_a_recent_folder_are_served(client, app, folder, outside):
    app.RECENTS_FILE.write_text(json.dumps([str(outside.parent)]))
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


def test_vendor_serves_only_the_map_files(client, app):
    for name in app.VENDOR_FILES:
        assert client.get(f'/vendor/{name}').status_code == 200
    for name in ('maplibre-gl-LICENSE.txt', '../photo_curator.py', '%2e%2e/photo_curator.py'):
        assert client.get(f'/vendor/{name}').status_code == 404


def test_security_headers(client):
    headers = client.get('/').headers
    assert headers['X-Content-Type-Options'] == 'nosniff'
    assert headers['X-Frame-Options'] == 'DENY'
    assert "default-src 'self'" in headers['Content-Security-Policy']
