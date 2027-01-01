"""The model files: only exactly the expected ones are ever used."""

import dataclasses
import hashlib
import json
import os
import re
import shlex
import shutil
import sqlite3
import ssl
import struct
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from fake_faces import a_face, body_entry, finder_entry
from helpers import save, scene, wait_until
from page_helpers import wait_until_done

from curator import bodies, cli, faces, folders, models, paths, store
from curator.brighter import Brighter
from curator.faces import Entry, ModelFile
from curator.paths import data_folder
from curator.store import open_store
from curator.workers import Stopped

ROOT = Path(__file__).resolve().parent.parent


def model_file(name, content, url=''):
    return ModelFile(name=name, title=name, url=url, size=len(content),
                     sha256=hashlib.sha256(content).hexdigest(), licence='MIT')


CONTENTS = {'finder.onnx': b'finds faces' * 1000, 'teller.onnx': b'tells them apart' * 5000}
ENTRY = Entry(id='small', version=1, load=dict, alike=0.4, alike_range=(0.3, 0.6), smallest=40,
              files=tuple(model_file(name, content) for name, content in CONTENTS.items()))


@pytest.fixture
def installed():
    folder = models.models_folder()
    folder.mkdir(parents=True)
    for name, content in CONTENTS.items():
        (folder / name).write_bytes(content)
    return folder


# ------------------------------------------------------------------------ checking

def test_correct_files_are_loaded(installed):
    assert models.is_installed(ENTRY)
    assert models.load(ENTRY) == CONTENTS


def test_nothing_is_installed():
    assert not models.is_installed(ENTRY)
    with pytest.raises(models.ModelError, match='not installed'):
        models.load(ENTRY)
    assert not models.models_folder().exists()


@pytest.mark.parametrize('damage', [
    lambda path: path.unlink(),
    lambda path: path.write_bytes(path.read_bytes()[:-1]),
    lambda path: path.write_bytes(b'X' + path.read_bytes()[1:]),
], ids=['missing', 'cut off', 'changed'])
def test_a_damaged_file_is_not_loaded(installed, damage):
    damage(installed / 'teller.onnx')
    for use in (models.is_installed, models.load):
        with pytest.raises(models.ModelError, match='teller.onnx'):
            use(ENTRY)


REAL = {file.name: file for entry in (faces.FINDER, faces.CURRENT, bodies.CURRENT)
        for file in entry.files}


def test_the_real_files_come_from_a_fixed_place():
    for file in REAL.values():
        assert file.url.startswith('https://media.githubusercontent.com/media/opencv/opencv_zoo/')
        assert file.url.endswith('/' + file.name) and len(file.sha256) == 64


# ------------------------------------------------------------- files that are in the app

LICENCES = {'face_detection_yunet_2026may.onnx': ('LICENSE-YuNet.txt', 'MIT License', 'MIT'),
            'object_detection_nanodet_2022nov.onnx': (
                'LICENSE-NanoDet.txt', 'Apache License', 'Apache 2.0')}


def test_the_included_files_are_the_expected_ones_and_have_their_licences():
    assert {name for name, file in REAL.items() if file.included} == set(LICENCES)
    assert {p.name for p in models.INCLUDED.iterdir()} == {
        *LICENCES, *(licence for licence, _, _ in LICENCES.values())}
    for name, (licence, title, short) in LICENCES.items():
        content, file = (models.INCLUDED / name).read_bytes(), REAL[name]
        assert len(content) == file.size and hashlib.sha256(content).hexdigest() == file.sha256
        assert title in (models.INCLUDED / licence).read_text(encoding='utf-8')
        assert file.licence == short
    assert 'Copyright (c) 2020 Shiqi Yu' in (models.INCLUDED / 'LICENSE-YuNet.txt').read_text(
        encoding='utf-8')
    assert '*.onnx binary' in (ROOT / '.gitattributes').read_text(encoding='utf-8')


PART_OF_APP = {'finder.onnx': CONTENTS['finder.onnx']}


@pytest.fixture
def included(tmp_path, monkeypatch):
    """A folder of files that are part of the app, for tests that damage them."""
    folder = tmp_path / 'included'
    folder.mkdir()
    (folder / 'finder.onnx').write_bytes(CONTENTS['finder.onnx'])
    monkeypatch.setattr(models, 'INCLUDED', folder)
    yield folder


def partly_included(entry=ENTRY):
    """An entry like the real one: its first file is part of the app, the second isn't."""
    first, second = entry.files
    return dataclasses.replace(entry, files=(dataclasses.replace(first, included=True), second))


def test_an_entry_with_only_included_files_is_always_installed(included):
    entry = dataclasses.replace(ENTRY, files=partly_included().files[:1])
    assert models.is_installed(entry) and models.load(entry) == PART_OF_APP
    assert models.missing(entry) == [] and not data_folder().exists()


def test_an_entry_with_included_and_installed_files(included):
    entry = partly_included()
    assert not models.is_installed(entry)
    assert [file.name for file in models.missing(entry)] == ['teller.onnx']
    models.models_folder().mkdir(parents=True)
    (models.models_folder() / 'teller.onnx').write_bytes(CONTENTS['teller.onnx'])
    assert models.is_installed(entry) and models.load(entry) == CONTENTS
    (models.models_folder() / 'teller.onnx').write_bytes(b'damaged')
    with pytest.raises(models.ModelError, match='teller.onnx') as error:
        models.is_installed(entry)
    assert not isinstance(error.value, models.IncludedError)


@pytest.mark.parametrize('with_the_other', [False, True])
@pytest.mark.parametrize('damage', [lambda path: path.unlink(),
                                    lambda path: path.write_bytes(b'damaged')],
                         ids=['missing', 'changed'])
def test_a_damaged_included_file(included, damage, with_the_other):
    """Whatever is installed: that can't repair it."""
    if with_the_other:
        models.models_folder().mkdir(parents=True)
        for name, content in CONTENTS.items():
            (models.models_folder() / name).write_bytes(content)
    damage(included / 'finder.onnx')
    for use in (models.is_installed, models.load):
        with pytest.raises(models.IncludedError, match='finder.onnx is part of Photo Curator, but '
                                                       'is missing or damaged. Download'):
            use(partly_included())
    assert 'finder.onnx' not in [file.name for file in models.missing(partly_included())]


def test_copies_of_an_earlier_version_are_not_used(included, installed):
    (installed / 'finder.onnx').write_bytes(b'damaged')
    assert models.is_installed(partly_included()) and models.load(partly_included()) == CONTENTS
    assert models.missing(partly_included()) == []


# ---------------------------------------------------------------------- installing

class Server:
    """Offers files on this computer, and remembers what it was asked."""

    def __init__(self):
        self.files, self.promised, self.requests = dict(CONTENTS), {}, []
        self.answers = threading.Event()     # cleared, nothing of a file is sent yet
        self.answers.set()
        self.go_on = threading.Event()       # cleared, half of each file is held back
        self.go_on.set()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                outer.requests.append((self.path, dict(self.headers)))
                content = outer.files.get(self.path[1:])
                if content is None:
                    return self.send_error(404)
                assert outer.answers.wait(30)
                self.send_response(200)
                self.send_header('Content-Length',
                                 str(outer.promised.get(self.path[1:], len(content))))
                self.end_headers()
                half = len(content) // 2
                self.wfile.write(content[:half])
                assert outer.go_on.wait(30)
                try:
                    self.wfile.write(content[half:])
                except OSError:              # the download was stopped
                    pass

            def log_message(self, *args):
                pass
        self.http = HTTPServer(('127.0.0.1', 0), Handler)
        self.url = f'http://127.0.0.1:{self.http.server_port}/'
        # Asked often whether to stop, so that a test doesn't wait for it.
        threading.Thread(target=self.http.serve_forever, args=(0.01,), daemon=True).start()

    def stop(self):
        self.answers.set()
        self.go_on.set()
        self.http.shutdown()
        self.http.server_close()


@pytest.fixture
def server(monkeypatch):
    for name in ('http_proxy', 'HTTP_PROXY', 'all_proxy', 'ALL_PROXY'):
        monkeypatch.delenv(name, raising=False)
    server = Server()
    monkeypatch.setattr(faces, 'CURRENT', dataclasses.replace(ENTRY, files=tuple(
        dataclasses.replace(file, url=server.url + file.name) for file in ENTRY.files)))
    yield server
    server.stop()


@pytest.fixture
def command(capsys):
    def run(*args):
        capsys.readouterr()
        code = cli.main([str(a) for a in args])
        out, err = capsys.readouterr()
        return code, out + err
    return run


def in_folder():
    folder = models.models_folder()
    return {p.name: p.read_bytes() for p in folder.iterdir()} if folder.exists() else {}


def test_a_first_installation(server, command):
    code, text = command('models', 'install', 'people')
    assert code == 0 and in_folder() == CONTENTS
    assert models.load(faces.CURRENT) == CONTENTS
    for file in faces.CURRENT.files:
        assert file.name in text and file.url in text and file.licence in text
    assert '0.1 MB in total' in text


def test_the_requests_say_nothing_about_the_user(server, command):
    command('models', 'install', 'people')
    assert [path for path, _ in server.requests] == ['/finder.onnx', '/teller.onnx']
    for _, headers in server.requests:
        assert set(headers) <= {'Accept-Encoding', 'Host', 'User-Agent', 'Connection'}
        assert headers['User-Agent'].startswith('Python-urllib/')


def test_a_repeated_installation(server, command):
    command('models', 'install', 'people')
    server.requests.clear()
    code, text = command('models', 'install', 'people')
    assert code == 0 and text.startswith('Already installed') and server.requests == []


def test_only_a_damaged_file_is_installed_again(server, command, installed):
    (installed / 'finder.onnx').write_bytes(b'damaged')
    assert command('models', 'install', 'people')[0] == 0
    assert [path for path, _ in server.requests] == ['/finder.onnx'] and in_folder() == CONTENTS


@pytest.mark.parametrize('content', [
    b'X' + CONTENTS['teller.onnx'][1:], CONTENTS['teller.onnx'] + b'more', b'short', b''],
    ids=['other', 'longer', 'shorter', 'empty'])
def test_a_wrong_file_is_not_installed(server, command, content):
    server.files['teller.onnx'] = content
    code, text = command('models', 'install', 'people')
    assert code == 1 and 'teller.onnx is not the expected file' in text
    assert set(in_folder()) == {'finder.onnx'}
    with pytest.raises(models.ModelError):
        models.load(faces.CURRENT)


def test_a_broken_connection(server, command):
    server.files['teller.onnx'] = CONTENTS['teller.onnx'][:1000]
    server.promised['teller.onnx'] = len(CONTENTS['teller.onnx'])
    code, text = command('models', 'install', 'people')
    assert code == 1 and 'teller.onnx could not be downloaded' in text
    assert 'try again' in text and set(in_folder()) == {'finder.onnx'}
    server.files, server.promised = dict(CONTENTS), {}
    server.requests.clear()
    assert command('models', 'install', 'people')[0] == 0
    assert [path for path, _ in server.requests] == ['/teller.onnx'] and in_folder() == CONTENTS


@pytest.mark.parametrize('problem', ['no server', 'no file'])
def test_no_network(server, command, problem):
    if problem == 'no server':
        server.stop()
    else:
        server.files.clear()
    code, text = command('models', 'install', 'people')
    assert code == 1 and 'finder.onnx could not be downloaded' in text
    assert '--from FOLDER' in text and in_folder() == {}


def test_ctrl_c_during_the_download(server, command, monkeypatch):
    def interrupt(*args, **options):
        raise KeyboardInterrupt
    monkeypatch.setattr(models.urllib.request, 'urlopen', interrupt)
    code, text = command('models', 'install', 'people')
    assert code == 130 and 'try again' in text and in_folder() == {}


def test_ctrl_c_in_the_middle_of_a_file(server, command, monkeypatch):
    monkeypatch.setattr(models, '_PART', 1000)

    def interrupt(self, done, total):
        if done > len(CONTENTS['finder.onnx']) + 5000:
            raise KeyboardInterrupt
    monkeypatch.setattr(cli._Progress, 'show_download', interrupt)
    code, text = command('models', 'install', 'people')
    assert code == 130 and 'Nothing incomplete was installed' in text
    assert in_folder() == {'finder.onnx': CONTENTS['finder.onnx']}


@pytest.mark.parametrize('late', [False, True], ids=['at once', 'late'])
def test_the_progress_of_a_download(server, monkeypatch, late):
    """Over all files, in parts. It is also reported while nothing arrives: as 0, if the server
    hasn't answered yet."""
    monkeypatch.setattr(models, '_PART', 1000)
    said, total = [], sum(map(len, CONTENTS.values()))
    if late:
        server.answers.clear()

    def progress(done, of):
        said.append((done, of))
        server.answers.set()
    models.install(faces.CURRENT, say=lambda text: None, progress=progress)
    done = [count for count, _ in said]
    assert {of for _, of in said} == {total} and done == sorted(done) and done[-1] == total
    assert done[0] == 0 or not late
    # Without the 0: on a busy computer, the server can also be late by itself.
    parts = sum(-(-len(content) // 1000) for content in CONTENTS.values())
    assert len(set(done) - {0}) == parts
    assert in_folder() == CONTENTS


def test_the_command_shows_the_progress(server, command):
    _, text = command('models', 'install', 'people')
    assert re.search(r'^\d+% of 0\.1 MB$', text, re.M)


def test_stopping_a_download(server, monkeypatch):
    monkeypatch.setattr(models, '_PART', 1000)

    def stop(done, total):
        if done > len(CONTENTS['finder.onnx']) + 5000:
            raise Stopped
    with pytest.raises(Stopped):
        models.install(faces.CURRENT, say=lambda text: None, progress=stop)
    assert in_folder() == {'finder.onnx': CONTENTS['finder.onnx']}      # that one was complete
    models.install(faces.CURRENT, say=lambda text: None)
    assert in_folder() == CONTENTS


def test_a_file_that_is_too_long_is_not_read_to_its_end(server, monkeypatch):
    server.files['finder.onnx'] = CONTENTS['finder.onnx'] + bytes(3_000_000)
    read = []
    is_expected = models._is_expected
    monkeypatch.setattr(models, '_is_expected', lambda content, file: (
        read.append(len(content)) or is_expected(content, file)))
    with pytest.raises(models.ModelError, match='not the expected file'):
        models.install(faces.CURRENT, say=lambda text: None)
    assert read == [len(CONTENTS['finder.onnx']) + 1] and in_folder() == {}


def test_only_what_is_not_included_is_installed(server, command, included, monkeypatch):
    monkeypatch.setattr(faces, 'CURRENT', partly_included(faces.CURRENT))
    code, text = command('models', 'install', 'people')
    assert code == 0 and 'needs this file' in text and 'finder.onnx' not in text
    assert [path for path, _ in server.requests] == ['/teller.onnx']
    assert in_folder() == {'teller.onnx': CONTENTS['teller.onnx']}
    assert models.load(faces.CURRENT) == CONTENTS
    assert command('models', 'install', 'people')[1].startswith('Already installed')
    assert command('models', 'remove', 'people')[0] == 0 and in_folder() == {}
    assert {p.name: p.read_bytes() for p in included.iterdir()} == PART_OF_APP


def test_installing_cannot_repair_an_included_file(server, command, included, monkeypatch):
    monkeypatch.setattr(faces, 'CURRENT', partly_included(faces.CURRENT))
    (included / 'finder.onnx').write_bytes(b'damaged')
    code, text = command('models', 'install', 'people')
    assert code == 1 and 'Download Photo Curator again.' in text
    assert server.requests == [] and in_folder() == {}


# -------------------------------------------------------------------- the certificates

@pytest.fixture
def secure(server, tmp_path):
    """The server with a certificate that only the returned file vouches for."""
    openssl = shutil.which('openssl')
    if not openssl:
        pytest.skip('making a certificate needs openssl')
    key, certificate = tmp_path / 'key.pem', tmp_path / 'certificate.pem'
    (tmp_path / 'openssl.cnf').write_text(
        '[req]\ndistinguished_name=dn\nx509_extensions=ext\nprompt=no\n[dn]\nCN=127.0.0.1\n'
        '[ext]\nsubjectAltName=IP:127.0.0.1\nbasicConstraints=critical,CA:TRUE\n')
    subprocess.run([openssl, 'req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2',
                    '-config', str(tmp_path / 'openssl.cnf'), '-keyout', str(key),
                    '-out', str(certificate)], check=True, capture_output=True)
    use_certificate(server, certificate, key)
    return certificate


def use_certificate(server, certificate, key):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate, key)
    server.http.socket = context.wrap_socket(server.http.socket, server_side=True)
    faces.CURRENT = dataclasses.replace(faces.CURRENT, files=tuple(
        dataclasses.replace(file, url=file.url.replace('http:', 'https:'))
        for file in faces.CURRENT.files))


@pytest.fixture
def company(server, tmp_path):
    """The server with a certificate as on some company networks: signed by the company, whose own
    certificate is returned, and without saying with which key. Python refuses that by itself
    since 3.13."""
    openssl = shutil.which('openssl')
    if not openssl:
        pytest.skip('making a certificate needs openssl')

    def run(*args):
        subprocess.run([openssl, *args], check=True, capture_output=True, cwd=tmp_path)
    (tmp_path / 'company.cnf').write_text(
        '[req]\ndistinguished_name=dn\nx509_extensions=ext\nprompt=no\n[dn]\nCN=Company\n'
        '[ext]\nbasicConstraints=critical,CA:TRUE\nkeyUsage=critical,keyCertSign\n'
        'subjectKeyIdentifier=hash\n')
    (tmp_path / 'server.cnf').write_text('subjectAltName=IP:127.0.0.1\n')
    run('req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-days', '2', '-config', 'company.cnf',
        '-keyout', 'company.key', '-out', 'company.pem')
    run('req', '-new', '-newkey', 'rsa:2048', '-nodes', '-config', 'company.cnf',
        '-subj', '/CN=127.0.0.1', '-keyout', 'server.key', '-out', 'server.csr')
    run('x509', '-req', '-in', 'server.csr', '-CA', 'company.pem', '-CAkey', 'company.key',
        '-CAcreateserial', '-days', '2', '-extfile', 'server.cnf', '-out', 'server.pem')
    use_certificate(server, tmp_path / 'server.pem', tmp_path / 'server.key')
    return tmp_path / 'company.pem'


def own_places(cafile=None, capath=None):
    return lambda: ssl.DefaultVerifyPaths(cafile, capath, '', '', '', '')


def test_an_unknown_certificate_is_refused(secure, server, command):
    code, text = command('models', 'install', 'people')
    assert code == 1 and 'could not be downloaded' in text and 'certificate' in text.lower()
    assert server.requests == [] and in_folder() == {}


@pytest.mark.parametrize('place', ['cafile', 'capath'])
def test_the_other_place_is_not_used_if_there_are_certificates(secure, server, command,
                                                               monkeypatch, tmp_path, place):
    (tmp_path / '0a1b2c3d.0').write_text('a certificate')        # as OpenSSL looks for them
    monkeypatch.setattr(models, '_OTHER_CERTIFICATES', secure)
    monkeypatch.setattr(models.ssl, 'get_default_verify_paths', own_places(
        **{place: str(tmp_path)}))
    assert command('models', 'install', 'people')[0] == 1 and server.requests == []


def test_the_certificate_of_a_company_network(company, server, command, monkeypatch, tmp_path):
    monkeypatch.setattr(models.ssl, 'get_default_verify_paths', own_places())
    monkeypatch.setattr(models, '_OTHER_CERTIFICATES', tmp_path / 'missing')
    assert command('models', 'install', 'people')[0] == 1                # an unknown company
    assert server.requests == [] and in_folder() == {}
    monkeypatch.setattr(models, '_OTHER_CERTIFICATES', company)
    assert command('models', 'install', 'people')[0] == 0 and in_folder() == CONTENTS


def test_the_other_place_is_used_if_there_are_none(secure, command, monkeypatch, tmp_path):
    monkeypatch.setattr(models.ssl, 'get_default_verify_paths', own_places())
    monkeypatch.setattr(models, '_OTHER_CERTIFICATES', tmp_path / 'missing')
    assert command('models', 'install', 'people')[0] == 1 and in_folder() == {}
    monkeypatch.setattr(models, '_OTHER_CERTIFICATES', secure)
    assert command('models', 'install', 'people')[0] == 0 and in_folder() == CONTENTS


def test_the_other_place_is_used_if_openssl_finds_nothing_in_the_folder(secure, command,
                                                                        monkeypatch, tmp_path):
    """As in Rocky 8: the folder exists, but only has files with all certificates."""
    folder = tmp_path / 'certs'
    folder.mkdir()
    shutil.copy(secure, folder / 'ca-bundle.crt')
    monkeypatch.setattr(models, '_OTHER_CERTIFICATES', folder / 'ca-bundle.crt')
    monkeypatch.setattr(models.ssl, 'get_default_verify_paths', own_places(capath=str(folder)))
    assert command('models', 'install', 'people')[0] == 0 and in_folder() == CONTENTS


# --------------------------------------------------------------- while the page looks on

def test_a_file_is_not_replaced_while_it_is_read(server, installed, monkeypatch):
    """Windows refuses that, and the page checks the files during a download."""
    path = installed / 'finder.onnx'
    path.write_bytes(b'damaged')
    reading, go_on, problems = threading.Event(), threading.Event(), []
    read, replace = Path.read_bytes, models.os.replace

    def slow_read(self):
        if self != path or threading.current_thread() is not reader:
            return read(self)
        reading.set()
        assert go_on.wait(30)
        reading.clear()
        return read(self)

    def replace_like_windows(source, target):
        if reading.is_set():
            problems.append(target)
            raise PermissionError(13, 'Access is denied')
        replace(source, target)
    monkeypatch.setattr(Path, 'read_bytes', slow_read)
    monkeypatch.setattr(models.os, 'replace', replace_like_windows)

    def look():
        with pytest.raises(models.ModelError):
            models.is_installed(faces.CURRENT)
    reader = threading.Thread(target=look)
    content, file = CONTENTS['finder.onnx'], faces.CURRENT.files[0]

    def save_it():
        try:
            models._save(content, file)
        except PermissionError:
            pass
    writer = threading.Thread(target=save_it)
    reader.start()
    assert reading.wait(30)
    writer.start()
    writer.join(0.5)
    go_on.set()
    writer.join(30), reader.join(30)
    assert problems == [] and in_folder() == CONTENTS


# ------------------------------------------------------------------------- on the page

def wait_for_request(server, count=1):
    wait_until(lambda: len(server.requests) >= count, server.requests)


def test_installing_on_the_page(server, client):
    assert client.get('/api/people/problem').json['can_install'] and server.requests == []
    assert client.post('/api/install/people').json == {'ok': True}
    assert wait_until_done(client, 'install') == {
        'running': False, 'progress': 100, 'status': 'Installed', 'error': None}
    assert in_folder() == CONTENTS
    assert client.get('/api/people/problem').json == {'problem': None, 'can_install': False}


def test_two_requests_start_one_download(server, client):
    server.go_on.clear()
    for _ in range(3):
        assert client.post('/api/install/people').json == {'ok': True}
    wait_for_request(server)
    assert client.get('/api/progress/install').json['running']
    server.go_on.set()
    assert wait_until_done(client, 'install')['status'] == 'Installed'
    assert [path for path, _ in server.requests] == ['/finder.onnx', '/teller.onnx']


def test_another_site_cannot_start_a_download(server, client, app):
    for headers in ({'Origin': 'https://evil.example'}, {'Host': 'evil.example'}):
        assert client.post('/api/install/people', headers=headers).status_code == 403
    assert client.get('/api/install/people').status_code == 405
    assert client.post('/api/install/crops').status_code == 404
    assert app.state['install']['status'] == 'Idle' and server.requests == []


def test_a_request_cannot_choose_what_is_downloaded(server, client):
    address = server.url + 'other.onnx'
    client.post(f'/api/install/people?url={address}&name=other.onnx',
                json={'url': address, 'name': 'other.onnx', 'files': [{'url': address}]})
    assert wait_until_done(client, 'install')['status'] == 'Installed'
    assert [path for path, _ in server.requests] == ['/finder.onnx', '/teller.onnx']
    assert in_folder() == CONTENTS


def test_stopping_on_the_page(server, client, monkeypatch):
    monkeypatch.setattr(models, '_PART', 1000)
    server.go_on.clear()
    client.post('/api/install/people')
    wait_for_request(server)
    assert client.post('/api/stop/install').json == {'ok': True}
    server.go_on.set()
    progress = wait_until_done(client, 'install')
    assert progress['status'].startswith('Stopped') and progress['error'] is None
    assert in_folder() == {} and client.get('/api/people/problem').json['can_install']
    client.post('/api/install/people')
    assert wait_until_done(client, 'install')['status'] == 'Installed' and in_folder() == CONTENTS


def test_stopping_a_connection_that_hangs(server, client):
    """Nothing arrives any more, and the server doesn't close the connection."""
    server.go_on.clear()
    client.post('/api/install/people')
    wait_for_request(server)
    client.post('/api/stop/install')
    start = time.monotonic()
    progress = wait_until_done(client, 'install')
    assert time.monotonic() - start < 5
    assert progress['status'].startswith('Stopped') and progress['error'] is None
    assert in_folder() == {}


@pytest.mark.parametrize('problem, says', [
    ('no server', 'could not be downloaded'), ('no file', 'could not be downloaded'),
    ('other', 'is not the expected file'), ('cut off', 'the connection was lost')])
def test_an_error_on_the_page(server, client, problem, says):
    if problem == 'no server':
        server.stop()
    elif problem == 'no file':
        server.files.clear()
    elif problem == 'other':
        server.files['finder.onnx'] = b'X' + CONTENTS['finder.onnx'][1:]
    else:
        server.files['finder.onnx'] = CONTENTS['finder.onnx'][:1000]
        server.promised['finder.onnx'] = len(CONTENTS['finder.onnx'])
    client.post('/api/install/people')
    progress = wait_until_done(client, 'install')
    assert says in progress['error'] and progress['error'].endswith('.') and in_folder() == {}
    # The folder for installing by hand is there, and says how.
    answer = client.get('/api/people/problem').json
    assert Path(answer['folder']).is_dir() and answer['files'][0]['url'].endswith('finder.onnx')
    for name, content in CONTENTS.items():
        (Path(answer['folder']) / name).write_bytes(content)
    assert client.get('/api/people/problem').json['problem'] is None


def test_a_step_can_run_meanwhile(server, client, cull, tmp_path):
    save(tmp_path / 'photos' / 'a.jpg', scene(1))
    server.go_on.clear()
    client.post('/api/install/people')
    wait_for_request(server)
    assert cull(tmp_path / 'photos') == {'a.jpg': 'sharp'}
    assert client.get('/api/progress/install').json['running']
    server.go_on.set()
    assert wait_until_done(client, 'install')['status'] == 'Installed'


# ------------------------------------------------------- what is left, and from a folder

def test_what_a_killed_installation_left_is_not_used(server, command):
    models.models_folder().mkdir(parents=True)
    (models.models_folder() / 'teller.onnx.part').write_bytes(CONTENTS['teller.onnx'][:10])
    assert not models.is_installed(faces.CURRENT)
    assert command('models', 'install', 'people')[0] == 0 and in_folder() == CONTENTS


def test_an_installation_from_a_folder(server, command, tmp_path):
    for name, content in CONTENTS.items():
        (tmp_path / name).write_bytes(content)
    code, _ = command('models', 'install', 'people', '--from', tmp_path)
    assert code == 0 and in_folder() == CONTENTS and server.requests == []


def test_a_folder_with_a_wrong_or_missing_file(server, command, tmp_path):
    assert command('models', 'install', 'people', '--from', tmp_path / 'missing')[0] == 2
    code, text = command('models', 'install', 'people', '--from', tmp_path)
    assert code == 1 and 'finder.onnx' in text
    (tmp_path / 'finder.onnx').write_bytes(b'something else')
    code, text = command('models', 'install', 'people', '--from', tmp_path)
    assert code == 1 and 'finder.onnx is not the expected file' in text
    assert in_folder() == {} and server.requests == []


# -------------------------------------------------------------------------- doctor

def people_check(command):
    code, text = command('doctor', '--json')
    (check,) = [c for c in json.loads(text)['checks'] if c['name'] == 'People recognition']
    assert code == 0
    return check['result'], check['detail']


def test_doctor(server, command):
    result, detail = people_check(command)
    assert result == 'ok' and 'optional' in detail and faces.CURRENT.install in detail
    assert not models.models_folder().exists() and server.requests == []
    command('models', 'install', 'people')
    assert people_check(command) == ('ok', 'installed')
    (models.models_folder() / 'teller.onnx').write_bytes(b'damaged')
    result, detail = people_check(command)
    assert result == 'warning' and 'teller.onnx' in detail and faces.CURRENT.install in detail


# ------------------------------------------------------------------------ removing

def in_data_folder(text):
    return [p.name for p in data_folder().rglob('*') if p.is_file() and text in p.read_bytes()]


@pytest.fixture
def used(tmp_path, installed, cull, client, monkeypatch):
    """A folder with a mark, face data and face thumbnails. Returns the folder and
    pieces of the saved vectors."""
    monkeypatch.setattr(faces, 'CURRENT', ENTRY)
    folder, pieces = tmp_path / 'photos', []
    for i in range(12):
        save(folder / f'{i}.jpg', scene(i, (80, 60)))
    cull(folder)
    client.post('/api/toggle-status', json={'path': str(folder / '1.jpg'), 'tier': 'blurry'})
    with open_store() as saved:
        for version in (1, 2):               # the second replaces the first
            for photo in saved.photos(folder, folders.list_images(folder)):
                found = [faces._to_saved(a_face(f'{version} {photo.name} {n}'))
                         for n in range(int(photo.path.stem))]
                saved.save_measurement(photo, 'faces:small', version, found)
                saved.save_measurement(photo, 'faces:other', version, found)
                pieces += [f['vector'][start:start + 24].encode()
                           for f in found for start in (0, 200, 600)]
    paths.face_folder().mkdir()
    (paths.face_folder() / 'face.jpg').write_bytes(b'a face')
    return folder, pieces


def saved_rows():
    with open_store() as saved:
        return (saved._query('SELECT * FROM mark'), saved._query('SELECT * FROM photo'),
                saved._query("SELECT * FROM measurement WHERE step NOT LIKE 'faces:%' "
                             'ORDER BY identity'))


def test_remove(used, command, app):
    _, pieces = used
    (models.models_folder() / 'finder.onnx.part').write_bytes(b'left by a killed installation')
    thumbs, before = paths.cache_folder() / 'thumb.jpg', saved_rows()
    thumbs.write_bytes(b'a photo')
    assert in_data_folder(pieces[-1]) and len(before[0]) == 1 and len(before[2]) == 12
    code, text = command('models', 'remove', 'people')
    assert code == 0 and 'the model files, the face data, the face thumbnails' in text
    assert not models.models_folder().exists() and not paths.face_folder().exists()
    assert [p for p in pieces if in_data_folder(p)] == []
    assert saved_rows() == before and thumbs.exists()
    code, text = command('models', 'remove', 'people')
    assert code == 0 and 'nothing to delete' in text


@pytest.mark.skipif(os.name == 'nt', reason='links need a special permission there')
def test_remove_does_not_follow_a_link(used, command, tmp_path, monkeypatch, capsys):
    """Another user of the computer could have put it in place of the cache folder."""
    link = tmp_path / 'link'
    link.symlink_to(paths.cache_folder())
    face = paths.face_folder() / 'face.jpg'
    monkeypatch.setattr(paths, 'cache_folder', lambda: link)
    capsys.readouterr()
    code = cli.main(['models', 'remove', 'people'])
    out, err = capsys.readouterr()
    assert code == 1 and out == ''
    assert 'Deleted: the model files, the face data. Everything else was kept' in err
    assert f'Not everything could be deleted: {link} was left as it is, because it is a link' in err
    assert face.read_bytes() == b'a face'


def ignored_rows():
    with open_store() as saved:
        return saved._query('SELECT * FROM ignored_face')


def test_remove_also_deletes_who_is_ignored(used, command):
    """For every model and version. The names of the steps are only in these rows."""
    folder, _ = used
    steps = ('faces:a removed model', 'faces:another one')
    with open_store() as saved:
        saved.delete_measurements(faces.STEP_PREFIX)
        those = [(photo, n) for photo in saved.photos(folder, folders.list_images(folder))
                 for n in range(20)]
        for step in steps:
            saved.set_ignored(those, step, 1, True)
        saved.set_ignored(those[:100], steps[0], 1, False)         # deleted rows leave traces
    models.remove(faces.CURRENT), command('models', 'remove', 'people')
    with open_store() as saved:
        saved.set_ignored(those, steps[1], 3, True)
    before = saved_rows()
    assert ignored_rows() and in_data_folder(steps[1].encode())
    code, text = command('models', 'remove', 'people')              # there are only marks
    assert code == 0 and 'Deleted: the face data.' in text
    assert ignored_rows() == [] and saved_rows() == before and len(before[0]) == 1
    assert [step for step in steps if in_data_folder(step.encode())] == []
    code, text = command('models', 'remove', 'people')
    assert code == 0 and 'nothing to delete' in text


def test_nothing_to_remove(command):
    code, text = command('models', 'remove', 'people')
    assert code == 0 and 'nothing to delete' in text and not data_folder().exists()


def test_remove_says_what_it_cannot_delete(used, command, monkeypatch):
    """Data that another program is reading, and a damaged file that was kept."""
    monkeypatch.setattr(store, '_WAIT', 0.1)
    kept = data_folder() / 'photo-curator-damaged-2026-01-01-000000.db'
    kept.write_bytes(b'may contain faces')
    reader = sqlite3.connect(data_folder() / store.FILE_NAME)
    reader.execute('BEGIN')
    reader.execute('SELECT * FROM measurement').fetchone()
    code, text = command('models', 'remove', 'people')
    reader.close()
    assert code == 1 and 'Not everything could be deleted' in text and str(kept) in text
    code, text = command('models', 'remove', 'people')
    assert code == 0 and kept.exists()
    assert [p for p in used[1] if in_data_folder(p)] == []


# ----------------------------------------------------------------------------- crops

BODY = b'finds bodies' * 2000
LIGHTNESS = {'faces': [17.2931], 'rest': 46.8375}


def left_of_the_lightness():
    return [text for text in (b'17.2931', b'46.8375', b':lightness') if in_data_folder(text)]


def crops_check(command):
    code, text = command('doctor', '--json')
    (check,) = [c for c in json.loads(text)['checks'] if c['name'] == 'Crop suggestions']
    assert code == 0
    return check['result'], check['detail']


def test_crops_need_no_installation(command, capsys):
    assert crops_check(command) == ('ok', 'can be used')
    with pytest.raises(SystemExit) as error:
        cli.main(['models', 'install', 'crops'])
    assert error.value.code == 2 and not models.models_folder().exists()


@pytest.mark.parametrize('entry', [faces.FINDER, bodies.CURRENT], ids=['faces', 'bodies'])
def test_doctor_finds_a_damaged_included_file(command, tmp_path, monkeypatch, entry):
    folder = shutil.copytree(models.INCLUDED, tmp_path / 'included')
    monkeypatch.setattr(models, 'INCLUDED', folder)
    (folder / entry.files[0].name).write_bytes(b'damaged')
    result, detail = crops_check(command)
    assert result == 'warning' and entry.files[0].name in detail
    assert 'Download Photo Curator again.' in detail and 'models install' not in detail
    result, detail = people_check(command)
    assert result == ('warning' if entry is faces.FINDER else 'ok')
    assert ('models install' in detail) == (entry is not faces.FINDER)


def accept_a_crop(folder):
    with open_store() as saved:
        (photo, *_) = saved.photos(folder, folders.list_images(folder))
        saved.save_measurement(photo, 'bodies:colours', 1, {'size': [9, 9], 'boxes': [[.1] * 4]})
        found = dataclasses.replace(a_face('someone'), vector=None)
        saved.save_measurement(photo, finder_entry().step, 1, [faces._to_saved(found)])
        saved.set_crop(photo, (0.1, 0.1, 0.5, 0.5))
        saved.save_measurement(photo, finder_entry().step + ':lightness', 1001, LIGHTNESS)
        saved.set_brighter(photo, Brighter(0.5, -4.25, -0.5))


def rows(table, where='1'):
    with open_store() as saved:
        return saved._query(f'SELECT * FROM {table} WHERE {where}')


@pytest.fixture
def with_older_files(used, monkeypatch):
    """Data and model files as the version before left them, and data of a search for crops.
    The included files are those of the tests."""
    monkeypatch.setattr(bodies, 'CURRENT', body_entry(files=(
        dataclasses.replace(model_file('bodies.onnx', BODY), included=True),)))
    monkeypatch.setattr(faces, 'CURRENT', partly_included())
    (models.models_folder() / 'bodies.onnx').write_bytes(BODY)
    accept_a_crop(used[0])
    with open_store() as saved:
        (photo, *_) = saved.photos(used[0], folders.list_images(used[0]))
        saved.save_measurement(photo, 'faces:small:lightness', 1001, LIGHTNESS)
    return used


def test_removing_what_crops_measured(with_older_files, command, included):
    """Everything else is kept, also the face data of People."""
    before = saved_rows()
    face_data = rows('measurement', "step LIKE 'faces%' AND step NOT LIKE 'faces:found%'")
    assert len(rows('measurement', "step LIKE 'faces:found%'")) == 2
    code, text = command('models', 'remove', 'crops')
    assert code == 0 and ('Deleted: the model file of an earlier version, what was measured '
                          'about faces for suggestions, where bodies were found.') in text
    assert in_folder() == CONTENTS
    assert rows('measurement', "step LIKE 'bodies%'") == [] and len(rows('crop')) == 1
    assert len(rows('brighter')) == 1
    assert rows('measurement', "step LIKE 'faces%'") == face_data and face_data
    assert saved_rows()[:2] == before[:2] and len(before[0]) == 1 and paths.face_folder().exists()
    assert {p.name: p.read_bytes() for p in included.iterdir()} == PART_OF_APP
    code, text = command('models', 'remove', 'crops')
    assert code == 0 and 'nothing to delete' in text


def test_removing_people_recognition_keeps_the_rest(with_older_files, command, included):
    """But not where faces are, also from looking for crops."""
    assert command('models', 'remove', 'people')[0] == 0
    assert in_folder() == {'bodies.onnx': BODY} and len(rows('crop')) == 1
    assert len(rows('brighter')) == 1 and left_of_the_lightness() == []
    assert rows('measurement', "step LIKE 'faces%'") == []
    assert len(rows('measurement', "step LIKE 'bodies%'")) == 1
    assert {p.name: p.read_bytes() for p in included.iterdir()} == PART_OF_APP


def test_only_data_of_crops_to_remove(command, tmp_path, cull):
    save(tmp_path / 'photos' / 'a.png', scene(1, (80, 60)))
    cull(tmp_path / 'photos')
    accept_a_crop(tmp_path / 'photos')
    code, text = command('models', 'remove', 'crops')
    assert code == 0 and 'Deleted: what was measured about faces for suggestions, where bodies' in text
    assert [step for _, step, *_ in rows('measurement')] == ['cull'] and len(rows('crop')) == 1


@pytest.mark.parametrize('how', ['people', 'crops', 'the page'])
def test_nothing_is_left_of_how_light_faces_are(command, client, tmp_path, cull, how):
    folder = tmp_path / 'photos'
    save(folder / 'a.png', scene(1, (80, 60)))
    cull(folder)
    with open_store() as saved:
        (photo,) = saved.photos(folder, folders.list_images(folder))
        saved.save_measurement(photo, finder_entry().step + ':lightness', 1001, LIGHTNESS)
        saved.set_brighter(photo, Brighter(0.5, -4.25, -0.5))
    assert len(left_of_the_lightness()) == 3
    if how == 'the page':
        assert client.post('/api/people/delete').status_code == 200
    else:
        assert command('models', 'remove', how)[0] == 0
    assert left_of_the_lightness() == []
    assert [step for _, step, *_ in rows('measurement')] == ['cull']
    assert [row[1:] for row in rows('brighter')] == [(0.5, -4.25, -0.5)]


def test_nothing_is_left_of_a_brighter_version_that_was_undone(client, tmp_path, cull):
    """If the face data is deleted afterwards, as SECURITY.md says."""
    folder, dark = tmp_path / 'photos', [-4.1 - i / 7 for i in range(8)]
    for i in range(8):
        save(folder / f'{i}.png', scene(i, (80, 60)))
    cull(folder)
    with open_store() as saved:
        photos = saved.photos(folder, folders.list_images(folder))
        for photo, value in zip(photos, dark):
            saved.set_brighter(photo, Brighter(0.5, value, -0.5))
    assert all(in_data_folder(struct.pack('>d', value)) for value in dark)
    with open_store() as saved:
        for photo in photos[1:]:
            saved.set_brighter(photo, None)
    assert client.post('/api/people/delete').status_code == 200
    assert [value for value in dark if in_data_folder(struct.pack('>d', value))] == dark[:1]


def test_no_crops_to_remove(command):
    code, text = command('models', 'remove', 'crops')
    assert code == 0 and 'nothing to delete' in text and not data_folder().exists()


# ----------------------------------------------------------------- the descriptions

@pytest.mark.parametrize('document', ['README.md', 'SECURITY.md'])
def test_the_commands_in_the_documentation_exist(document):
    text = (ROOT / document).read_text(encoding='utf-8')
    commands = re.findall(r'^python3? -m curator (models .*)$', text, re.M)
    assert commands
    for line in commands:
        cli._parser().parse_args(shlex.split(line, comments=True))
