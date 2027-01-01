"""Only the app's own page may use the server, and only for chosen folders."""

import ctypes
import json
import os
import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from helpers import save, scene
from page_helpers import start, whole_page

from curator import paths
from web import system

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
    # Another scheme is not the app's page, whatever comes after it.
    ('https://localhost', 403), ('https://127.0.0.1:{port}', 403), ('file://127.0.0.1:{port}', 403),
    ('custom-app://localhost', 403), ('://127.0.0.1:{port}', 403), (' http://127.0.0.1:{port}', 403),
    # Without a port: a page on port 80 of this computer, which is another program's.
    ('http://127.0.0.1', 403), ('Http://LocalHost', 403), ('http://localhost:', 403),
])
def test_origin(client, app, origin, status):
    before = app.state['settings'].top
    response = client.post('/api/weights', json={'topn': before + 1},
                           headers={'Origin': origin.format(port=app.PORT)})
    assert response.status_code == status
    assert app.state['settings'].top == before + (status == 200)


@pytest.mark.parametrize('file', ['/static/page.js', '/static/page.css'])
def test_the_files_of_the_page_are_guarded_too(client, file):
    answer = client.get(file)
    assert answer.status_code == 200 and answer.headers['X-Content-Type-Options'] == 'nosniff'
    assert answer.headers['Cache-Control'] == 'no-cache'     # the browser asks if it has changed
    for header, value in (('Host', 'evil.example'), ('Origin', 'https://evil.example')):
        assert client.get(file, headers={header: value}).status_code == 403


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


def test_what_the_app_holds_is_only_for_its_own_page(client, app, folder):
    own = f'127.0.0.1:{app.PORT}'
    for headers, status in (({'Host': own}, 200), ({'Host': own, 'Origin': f'http://{own}'}, 200),
                            ({'Host': f'evil.example:{app.PORT}'}, 403),
                            ({'Host': own, 'Origin': 'https://evil.example'}, 403)):
        response = client.get('/api/state', headers=headers)
        assert (headers, response.status_code) == (headers, status)
        assert (response.is_json and response.json['folder']) == (status == 200 and str(folder))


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


def test_a_path_that_no_file_can_have(client, folder):
    assert statuses(client, f'{folder}/a\0.jpg') == {404}


def test_a_name_longer_than_any_file_can_have(client, folder):
    assert statuses(client, folder / f'{"a" * 5000}.jpg') == {404}


def test_a_card_that_was_removed(client, app, folder):
    """The folder is still chosen, but nothing in it is there any more."""
    (folder / 'mine.jpg').unlink()
    folder.rmdir()
    assert statuses(client, folder / 'mine.jpg') == {404}


def test_a_defect_is_not_taken_for_a_wrong_path(client, folder, monkeypatch):
    def defect(path):
        raise RuntimeError('a defect')
    monkeypatch.setattr(os.path, 'realpath', defect)
    monkeypatch.setitem(client.application.config, 'TESTING', True)      # else it is a 500
    with pytest.raises(RuntimeError):
        client.get('/api/thumb', query_string={'path': str(folder / 'mine.jpg')})


# --------------------------------------------------------------- the recent folders

# What can be in the file if another program wrote it, or if it was damaged.
@pytest.mark.parametrize('content', [
    b'', b'no JSON', b'["cut off', b'\xff\xfe\x00', b'null', b'5', b'"/text"', b'{"a": 1}',
    b'[null, 5, ["x"], {"y": 1}]', b'["with a \\u0000 in it"]',
    pytest.param(b'[' * 100_000, id='nested too deeply')])
def test_a_damaged_list_of_recent_folders(client, folder, outside, monkeypatch, content):
    monkeypatch.setattr(system, 'detect_sd_cards', lambda: [])
    paths.recents_file().write_bytes(content)
    shown = client.get('/api/shortcuts')
    assert shown.status_code == 200
    assert all(isinstance(recent, str) for recent in shown.json['recent'])
    assert statuses(client, folder / 'mine.jpg') == {200}
    assert statuses(client, folder / 'gone.jpg') == statuses(client, outside) == {404}
    start(client, 'cull', folder)            # which adds the folder to the list
    assert client.get('/api/shortcuts').json['recent'][0] == str(folder)


def test_a_missing_list_of_recent_folders(client, folder):
    assert not paths.recents_file().exists() and system.load_recents() == []
    assert statuses(client, folder / 'mine.jpg') == {200}


def test_a_list_of_recent_folders_that_cannot_be_used(client, folder):
    """It can neither be read nor written, here because it is a folder."""
    paths.recents_file().mkdir()
    assert system.load_recents() == []
    assert statuses(client, folder / 'mine.jpg') == {200}
    assert start(client, 'cull', folder)['status'].startswith('Done')


def test_a_defect_is_not_taken_for_a_damaged_list(monkeypatch):
    def defect(*args):
        raise RuntimeError('a defect')
    paths.recents_file().write_text('[]')
    monkeypatch.setattr(system.json, 'loads', defect)
    with pytest.raises(RuntimeError):
        system.load_recents()


# ------------------------------------------------------------------ memory cards

@pytest.fixture
def windows(monkeypatch):
    """The drives A: (removable, without a card), C: (fixed), D: (DVD), E: (a card) and Z: (in the
    network), as Windows says it."""
    kinds = {'A:\\': 2, 'C:\\': 3, 'D:\\': 5, 'E:\\': 2, 'Z:\\': 4}
    kernel = SimpleNamespace(GetLogicalDrives=lambda: sum(1 << ord(d[0]) - 65 for d in kinds),
                             GetDriveTypeW=kinds.__getitem__)
    monkeypatch.setattr(ctypes, 'windll', SimpleNamespace(kernel32=kernel), raising=False)
    monkeypatch.setattr(system, 'os', SimpleNamespace(name='nt'))
    return kernel


def test_only_drives_that_can_have_a_card(windows):
    assert list(map(str, system._sd_roots())) == ['A:\\', 'C:\\', 'E:\\']


def test_never_all_drives(windows):
    """An error is reported, instead of looking for each letter from A to Z: that can take very
    long."""
    def defect(letter):
        raise OSError('a defect')
    windows.GetDriveTypeW = defect
    with pytest.raises(OSError):
        system._sd_roots()


@pytest.mark.skipif(os.name != 'nt', reason='asks Windows for the drives')
def test_the_drives_of_this_computer():
    assert Path(os.environ['SystemDrive'] + '\\') in system._sd_roots()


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
    page = whole_page(client)
    assert re.findall(r'(?:https?|wss?):|["\'(`]//', page) == []


def test_the_map_files_are_gone(client):
    assert client.get('/vendor/map.js').status_code == 404
