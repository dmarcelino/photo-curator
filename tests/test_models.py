"""The model files: only exactly the expected ones are ever used."""

import dataclasses
import hashlib
import json
import re
import shlex
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from fake_faces import a_face, body_entry
from helpers import save, scene

from curator import bodies, cli, faces, folders, models, store
from curator.faces import Entry, ModelFile
from curator.store import data_folder, open_store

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


def test_the_real_files_come_from_a_fixed_place():
    for file in faces.CURRENT.files:
        assert file.url.startswith('https://media.githubusercontent.com/media/opencv/opencv_zoo/')
        assert file.url.endswith('/' + file.name) and len(file.sha256) == 64


# ---------------------------------------------------------------------- installing

class Server:
    """Offers files on this computer, and remembers what it was asked."""

    def __init__(self):
        self.files, self.promised, self.requests = dict(CONTENTS), {}, []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                outer.requests.append((self.path, dict(self.headers)))
                content = outer.files.get(self.path[1:])
                if content is None:
                    return self.send_error(404)
                self.send_response(200)
                self.send_header('Content-Length',
                                 str(outer.promised.get(self.path[1:], len(content))))
                self.end_headers()
                self.wfile.write(content)

            def log_message(self, *args):
                pass
        self.http = HTTPServer(('127.0.0.1', 0), Handler)
        self.url = f'http://127.0.0.1:{self.http.server_port}/'
        # Asked often whether to stop, so that a test doesn't wait for it.
        threading.Thread(target=self.http.serve_forever, args=(0.01,), daemon=True).start()

    def stop(self):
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
    folders.FACE_DIR.mkdir()
    (folders.FACE_DIR / 'face.jpg').write_bytes(b'a face')
    return folder, pieces


def saved_rows():
    with open_store() as saved:
        return (saved._query('SELECT * FROM mark'), saved._query('SELECT * FROM photo'),
                saved._query("SELECT * FROM measurement WHERE step NOT LIKE 'faces:%' "
                             'ORDER BY identity'))


def test_remove(used, command, app):
    _, pieces = used
    (models.models_folder() / 'finder.onnx.part').write_bytes(b'left by a killed installation')
    thumbs, before = app.THUMB_DIR / 'thumb.jpg', saved_rows()
    thumbs.write_bytes(b'a photo')
    assert in_data_folder(pieces[-1]) and len(before[0]) == 1 and len(before[2]) == 12
    code, text = command('models', 'remove', 'people')
    assert code == 0 and 'the model files, the face data, the face thumbnails' in text
    assert not models.models_folder().exists() and not folders.FACE_DIR.exists()
    assert [p for p in pieces if in_data_folder(p)] == []
    assert saved_rows() == before and thumbs.exists()
    code, text = command('models', 'remove', 'people')
    assert code == 0 and 'nothing to delete' in text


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


# ------------------------------------------------------------------ the model for crops

BODY = b'finds bodies' * 2000


@pytest.fixture
def both(server, monkeypatch):
    """People recognition and the model for crops, both offered by the server."""
    server.files['bodies.onnx'] = BODY
    monkeypatch.setattr(bodies, 'CURRENT', body_entry(files=(
        model_file('bodies.onnx', BODY, server.url + 'bodies.onnx'),)))
    return server


def crops_check(command):
    code, text = command('doctor', '--json')
    (check,) = [c for c in json.loads(text)['checks'] if c['name'] == 'Crop suggestions']
    assert code == 0
    return check['result'], check['detail']


def test_installing_the_model_for_crops(both, command):
    command('models', 'install', 'people')
    both.requests.clear()
    code, text = command('models', 'install', 'crops')
    assert code == 0 and in_folder() == {**CONTENTS, 'bodies.onnx': BODY}
    (file,) = bodies.CURRENT.files
    assert all(part in text for part in (file.name, file.url, file.licence, '0.0 MB'))
    assert 'people recognition' not in text
    assert [path for path, _ in both.requests] == ['/bodies.onnx']
    code, text = command('models', 'install', 'crops')
    assert code == 0 and text.startswith('Already installed') and len(both.requests) == 1


def test_installing_it_without_people_recognition(both, command):
    for _ in range(2):                                   # also if it is there already
        code, text = command('models', 'install', 'crops')
        assert code == 0 and faces.CURRENT.install in text
    assert in_folder() == {'bodies.onnx': BODY}


def test_a_wrong_or_damaged_model_for_crops(both, command):
    both.files['bodies.onnx'] = b'X' + BODY[1:]
    code, text = command('models', 'install', 'crops')
    assert code == 1 and 'bodies.onnx is not the expected file' in text and in_folder() == {}
    both.files['bodies.onnx'] = BODY
    models.models_folder().mkdir(exist_ok=True)
    (models.models_folder() / 'bodies.onnx').write_bytes(b'damaged')
    assert command('models', 'install', 'crops')[0] == 0 and in_folder() == {'bodies.onnx': BODY}


def test_the_model_for_crops_from_a_folder(both, command, tmp_path):
    assert command('models', 'install', 'crops', '--from', tmp_path)[0] == 1
    (tmp_path / 'bodies.onnx').write_bytes(BODY)
    assert command('models', 'install', 'crops', '--from', tmp_path)[0] == 0
    assert in_folder() == {'bodies.onnx': BODY} and both.requests == []


def test_doctor_checks_the_model_for_crops(both, command):
    result, detail = crops_check(command)
    assert result == 'ok' and 'optional' in detail and bodies.CURRENT.install in detail
    command('models', 'install', 'crops')
    result, detail = crops_check(command)
    assert result == 'ok' and 'not usable yet' in detail and faces.CURRENT.install in detail
    command('models', 'install', 'people')
    assert crops_check(command) == ('ok', 'installed')
    (models.models_folder() / 'bodies.onnx').write_bytes(b'damaged')
    result, detail = crops_check(command)
    assert result == 'warning' and 'bodies.onnx' in detail and bodies.CURRENT.install in detail
    assert people_check(command) == ('ok', 'installed')


def accept_a_crop(folder):
    with open_store() as saved:
        (photo, *_) = saved.photos(folder, folders.list_images(folder))
        saved.save_measurement(photo, 'bodies:colours', 1, {'size': [9, 9], 'boxes': [[.1] * 4]})
        saved.set_crop(photo, (0.1, 0.1, 0.5, 0.5))


def rows(table, where='1'):
    with open_store() as saved:
        return saved._query(f'SELECT * FROM {table} WHERE {where}')


def test_removing_the_model_for_crops(used, command, monkeypatch):
    """Everything else is kept, also face data."""
    monkeypatch.setattr(bodies, 'CURRENT', body_entry(files=(model_file('bodies.onnx', BODY),)))
    (models.models_folder() / 'bodies.onnx').write_bytes(BODY)
    accept_a_crop(used[0])
    before, face_data = saved_rows(), rows('measurement', "step LIKE 'faces%'")
    code, text = command('models', 'remove', 'crops')
    assert code == 0 and 'Deleted: the model file, the body data.' in text
    assert in_folder() == CONTENTS
    assert rows('measurement', "step LIKE 'bodies%'") == [] and len(rows('crop')) == 1
    assert rows('measurement', "step LIKE 'faces%'") == face_data and face_data
    assert saved_rows()[:2] == before[:2] and len(before[0]) == 1 and folders.FACE_DIR.exists()
    code, text = command('models', 'remove', 'crops')
    assert code == 0 and 'nothing to delete' in text


def test_removing_people_recognition_keeps_the_rest(used, command, monkeypatch):
    monkeypatch.setattr(bodies, 'CURRENT', body_entry(files=(model_file('bodies.onnx', BODY),)))
    (models.models_folder() / 'bodies.onnx').write_bytes(BODY)
    accept_a_crop(used[0])
    assert command('models', 'remove', 'people')[0] == 0
    assert in_folder() == {'bodies.onnx': BODY} and len(rows('crop')) == 1
    assert len(rows('measurement', "step LIKE 'bodies%'")) == 1


def test_no_model_for_crops_to_remove(command):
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
