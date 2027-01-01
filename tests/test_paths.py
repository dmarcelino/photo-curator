"""The cache folder: private to the user, and a new one if the usual one can't be. And what a
folder that the user names can be: a problem, or the same one as another."""

import atexit
import os
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from helpers import link_to, save, scene, snapshot

from curator import paths
from curator.folders import delete_face_thumbnails, folder_problem, same_folder

ROOT = Path(__file__).resolve().parent.parent
THE_REAL_ONE = paths.cache_folder            # before conftest.py puts another one in its place
NAME = 'photocurator_thumbs'

with_permissions = pytest.mark.skipif(
    not hasattr(os, 'getuid'), reason='this system has no user ids and no permissions like these')


def mode(path):
    return os.lstat(path).st_mode & 0o777


@pytest.fixture
def at_the_end(monkeypatch):
    """What the app would do when it ends, in place of doing that when the tests end."""
    todo = []
    monkeypatch.setattr(atexit, 'register', todo.append)
    monkeypatch.setattr(signal, 'signal', lambda *_: None)
    return todo


@pytest.fixture
def temp(tmp_path, monkeypatch, at_the_end):
    """An empty folder in place of the system's temporary folder, and the real cache_folder()."""
    temp = tmp_path / 'temp'
    temp.mkdir()
    monkeypatch.setattr(tempfile, 'tempdir', str(temp))
    monkeypatch.setattr(paths, 'cache_folder', THE_REAL_ONE)
    monkeypatch.setattr(paths, '_instead', None, raising=False)
    assert paths.cache_folder() == temp / NAME
    return temp


def new_one(temp, caplog):
    """The folder that is used in place of the usual one. Checks what holds for each."""
    paths.prepare_cache_folder()
    folder = paths.cache_folder()
    assert folder != temp / NAME and folder.parent == temp and folder.is_dir()
    assert mode(folder) == 0o700 and list(folder.iterdir()) == []
    assert paths.cache_folder() == folder and paths.face_folder() == folder / 'faces'
    (entry,) = [r for r in caplog.records if r.name == 'curator.paths']
    assert entry.levelname == 'WARNING'
    assert str(temp / NAME) in entry.getMessage() and str(folder) in entry.getMessage()
    return folder


# ------------------------------------------------------------------- the usual one

def test_a_new_folder(temp, at_the_end):
    paths.prepare_cache_folder()
    assert paths.cache_folder() == temp / NAME and (temp / NAME).is_dir()
    assert os.name == 'nt' or mode(temp / NAME) == 0o700
    assert at_the_end == []                  # it stays


@with_permissions
def test_an_existing_folder_becomes_private(temp, caplog, at_the_end):
    (temp / NAME).mkdir()
    (temp / NAME).chmod(0o755)
    (temp / NAME / 'a.jpg').write_bytes(b'thumbnail')
    paths.prepare_cache_folder()
    assert paths.cache_folder() == temp / NAME and mode(temp / NAME) == 0o700
    assert (temp / NAME / 'a.jpg').read_bytes() == b'thumbnail'
    assert caplog.records == at_the_end == []


def test_a_system_without_user_ids(temp, monkeypatch, caplog):
    """Such as Windows: as before, the folder is created and no permission is changed."""
    monkeypatch.delattr(os, 'getuid', raising=False)
    monkeypatch.setattr(os, 'chmod', None)
    paths.prepare_cache_folder()
    paths.prepare_cache_folder()
    assert paths.cache_folder() == temp / NAME and (temp / NAME).is_dir()
    assert caplog.records == []


# --------------------------------------------------------- when that one can't be used

@with_permissions
def test_a_folder_of_another_user(temp, tmp_path, monkeypatch, caplog, client, app):
    (temp / NAME).mkdir()
    (temp / NAME).chmod(0o777)
    (temp / NAME / 'theirs.jpg').write_bytes(b'theirs')
    before, me = snapshot(temp / NAME), os.getuid()
    monkeypatch.setattr(os, 'getuid', lambda: me + 1)
    folder = new_one(temp, caplog)
    assert 'belongs to another user' in caplog.text
    # The page uses it, and a photo folder that contains it is refused.
    photo = save(tmp_path / 'photos' / 'a.jpg', scene(1))
    app.state['folder'] = str(photo.parent)
    assert client.get('/api/thumb', query_string={'path': str(photo)}).status_code == 200
    assert len(list(folder.glob('*.jpg'))) == 1
    assert folder_problem(str(folder)) and folder_problem(str(temp))
    assert folder_problem(str(photo.parent)) is None
    assert snapshot(temp / NAME) == before


# ------------------------------------------------- a folder that is gone while the page runs

def ask_for_pictures(tmp_path, client, app, *routes):
    """The status of each picture, which is made now."""
    photo = save(tmp_path / 'photos' / 'a.png', scene(1))
    app.state['folder'] = str(photo.parent)
    return [client.get(route, query_string={'path': str(photo)}).status_code for route in routes]


def test_the_system_removed_the_folder(temp, tmp_path, client, app, caplog, at_the_end):
    """It comes back, as private as before, and the pictures work without a restart."""
    paths.prepare_cache_folder()
    (temp / NAME).rmdir()
    assert ask_for_pictures(tmp_path, client, app, '/api/thumb', '/api/image') == [200, 200]
    assert paths.cache_folder() == temp / NAME and len(list((temp / NAME).iterdir())) == 2
    assert os.name == 'nt' or mode(temp / NAME) == 0o700
    assert caplog.records == at_the_end == []


@with_permissions
def test_someone_else_took_the_place_of_the_removed_folder(temp, tmp_path, client, app,
                                                           monkeypatch, caplog):
    paths.prepare_cache_folder()
    (temp / NAME).rmdir()
    me, make = os.getuid(), Path.mkdir

    def theirs_first(folder, *args, **options):        # between the look and the making
        make(folder, *args, **options)
        if folder == temp / NAME:
            monkeypatch.setattr(os, 'getuid', lambda: me + 1)
    monkeypatch.setattr(Path, 'mkdir', theirs_first)
    assert ask_for_pictures(tmp_path, client, app, '/api/thumb') == [404]
    assert list((temp / NAME).iterdir()) == []
    assert 'belongs to another user' in caplog.text


@with_permissions
def test_the_new_folder_does_not_come_back(tmp_path, instead, client, app):
    """It is gone because the app ends."""
    instead.rmdir()
    assert ask_for_pictures(tmp_path, client, app, '/api/thumb') == [404]
    assert not instead.exists() and paths.cache_folder() == instead


@pytest.mark.parametrize('folder', ['', None, 5, ['photos']])
def test_no_folder_is_a_problem(folder):
    assert folder_problem(folder) == 'Say which folder'


def test_a_folder_that_does_not_exist_is_a_problem(tmp_path):
    (tmp_path / 'file').write_text('no folder')
    for folder in (str(tmp_path / 'missing'), str(tmp_path / 'file'), 'a\0b'):
        assert folder_problem(folder) == f'The photo folder does not exist: {folder}'


def both_ways(a, b):
    """same_folder(), which must not depend on which folder comes first."""
    result = same_folder(a, b)
    assert type(result) is bool and same_folder(b, a) is result
    return result


def test_the_same_folder_under_another_name(tmp_path):
    folder = tmp_path / 'photos'
    (folder / 'inner').mkdir(parents=True)
    for other in (folder, str(folder), f'{folder}{os.sep}', folder / 'inner' / '..',
                  os.path.join(tmp_path, '.', 'photos')):
        assert both_ways(str(folder), other), other


def test_a_link_to_a_folder_is_that_folder(tmp_path):
    folder = tmp_path / 'photos'
    folder.mkdir()
    link = link_to(tmp_path / 'link', folder)
    assert both_ways(str(folder), str(link)) and both_ways(f'{folder}{os.sep}', f'{link}{os.sep}')
    assert not both_ways(str(tmp_path), str(link))


def test_another_case_of_the_name(tmp_path):
    """The same folder if the system finds it under that name, and otherwise another one, or none."""
    folder, other = tmp_path / 'photos', tmp_path / 'PHOTOS'
    folder.mkdir()
    ignores_case = other.is_dir()
    assert both_ways(str(folder), str(other)) is ignores_case
    if not ignores_case:
        other.mkdir()
        assert not both_ways(str(folder), str(other))


def test_other_folders(tmp_path):
    for name in ('photos', 'photos 2'):
        (tmp_path / name).mkdir()
    folder, gone = str(tmp_path / 'photos'), str(tmp_path / 'gone')
    for other in (str(tmp_path / 'photos 2'), str(tmp_path), gone, '', None, 'a\0b', '\ud800'):
        assert not both_ways(folder, other), other
    assert both_ways(gone, gone) and not both_ways(gone, str(tmp_path / 'gone too'))
    assert not both_ways(None, None) and not both_ways('', '')


@with_permissions
def test_a_link_is_not_followed(temp, tmp_path, caplog):
    target = tmp_path / 'target'
    target.mkdir()
    target.chmod(0o755)
    before = snapshot(target)
    (temp / NAME).symlink_to(target)
    new_one(temp, caplog)
    assert snapshot(target) == before and (temp / NAME).is_symlink()


@with_permissions
def test_a_file_with_the_name_of_the_folder(temp, caplog):
    (temp / NAME).write_text('a file')
    new_one(temp, caplog)
    assert (temp / NAME).read_text() == 'a file'


@with_permissions
def test_a_folder_that_cannot_be_made_private(temp, monkeypatch, caplog):
    def refuse(*_, **__):
        raise PermissionError(1, 'Operation not permitted')
    monkeypatch.setattr(os, 'chmod', refuse)
    new_one(temp, caplog)
    assert 'Operation not permitted' in caplog.text


# ------------------------------------------------------------------- when the app ends

@pytest.fixture
def instead(temp, caplog):
    (temp / NAME).write_text('a file')
    return new_one(temp, caplog)


@with_permissions
def test_the_new_folder_is_removed_at_the_end(temp, tmp_path, instead, at_the_end):
    outside = save(tmp_path / 'outside' / 'a.jpg', scene(1, (80, 60)))
    before = snapshot(outside.parent)
    (instead / 'faces').mkdir()
    (instead / 'faces' / 'face.jpg').write_bytes(b'face')
    (instead / 'link').symlink_to(outside.parent)
    (temp / f'{NAME}_other').mkdir()
    (remove,) = at_the_end
    remove()
    assert sorted(p.name for p in temp.iterdir()) == [NAME, f'{NAME}_other']
    assert snapshot(outside.parent) == before
    remove()                                 # already gone


@with_permissions
@pytest.mark.parametrize('what', ['folder', 'link'])
def test_what_someone_else_put_there_is_not_removed(tmp_path, instead, at_the_end, what):
    instead.rename(tmp_path / 'moved')
    theirs = instead if what == 'folder' else tmp_path / 'theirs'
    save(theirs / 'a.jpg', scene(1, (80, 60)))
    if what == 'link':
        instead.symlink_to(theirs)
    before = snapshot(theirs)
    (remove,) = at_the_end
    remove()
    assert snapshot(theirs) == before and instead.is_symlink() == (what == 'link')


@with_permissions
@pytest.mark.parametrize('how', ['', 'SIGTERM', 'SIGHUP', 'SIGINT'])
def test_a_program_that_ends(tmp_path, how):
    """Its own process, because this is about how a program ends. The launchers end the app with
    SIGTERM, and closing a window sends SIGHUP."""
    target, temp = tmp_path / 'target', tmp_path / 'temp'
    save(target / 'a.jpg', scene(1, (80, 60)))
    temp.mkdir()
    (temp / NAME).symlink_to(target)
    before = snapshot(target)
    program = ('import sys, time\n'
               'from curator import paths\n'
               'paths.prepare_cache_folder()\n'
               'paths.face_folder().mkdir()\n'
               '(paths.face_folder() / "face.jpg").write_bytes(b"face")\n'
               'print(paths.cache_folder(), flush=True)\n'
               'time.sleep(60 if sys.argv[1] else 0)\n')
    with subprocess.Popen([sys.executable, '-c', program, how], cwd=ROOT, text=True,
                          env={**os.environ, 'TMPDIR': str(temp)}, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as process:
        try:
            folder = Path(process.stdout.readline().strip())
            assert folder.parent == temp and folder.name.startswith(f'{NAME}_')
            if how:
                assert (folder / 'faces' / 'face.jpg').exists()
                process.send_signal(getattr(signal, how))
            process.wait(30)
        finally:
            process.kill()
    assert [p.name for p in temp.iterdir()] == [NAME]
    assert snapshot(target) == before


@with_permissions
@pytest.mark.parametrize('first', ['SIGTERM', 'SIGHUP', 'SIGINT'])
@pytest.mark.parametrize('second', ['SIGTERM', 'SIGHUP', 'SIGINT'])
def test_a_second_signal_while_the_folder_is_removed(tmp_path, first, second):
    """The launcher for Linux sends two. The program sends itself the second one here, so that it
    comes when the first file is about to be deleted."""
    assert end_of(tmp_path, f"""
(folder / 'face.jpg').write_bytes(b'face')
unlink = os.unlink

def second_signal_then(*args, **options):
    os.unlink = unlink
    os.kill(os.getpid(), signal.{second})
    unlink(*args, **options)
os.unlink = second_signal_then
os.kill(os.getpid(), signal.{first})
time.sleep(60)
""") == ([NAME], '')


@with_permissions
def test_a_thread_that_still_writes(tmp_path):
    """The threads that answer requests don't end before the folder is removed."""
    assert end_of(tmp_path, """
begun = threading.Event()

def write():
    for n in itertools.count():
        try:
            (paths.face_folder() / f'{n}.jpg').write_bytes(b'face')
            (paths.cache_folder() / f'{n}.jpg').write_bytes(b'photo')
        except OSError:
            pass
        if n == 200:
            begun.set()
for _ in range(4):
    threading.Thread(target=write, daemon=True).start()
begun.wait(30)
os.kill(os.getpid(), signal.SIGTERM)
time.sleep(60)
""") == ([NAME], '')


def end_of(tmp_path, program):
    """Run a program that uses a new folder. Returns what is left in the temporary folder, and
    what the program says at its end."""
    temp = tmp_path / 'temp'
    temp.mkdir()
    (temp / NAME).write_text('a file')
    begin = ('import itertools, os, signal, sys, threading, time\n'
             'from curator import paths\n'
             'paths.prepare_cache_folder()\n'
             'folder = paths.face_folder()\n'
             'folder.mkdir()\n'
             'print("begins", file=sys.stderr, flush=True)\n')
    ended = subprocess.run([sys.executable, '-c', begin + program], cwd=ROOT, text=True, timeout=50,
                           env={**os.environ, 'TMPDIR': str(temp)}, capture_output=True)
    said = ended.stderr.partition('begins\n')[2]
    return sorted(p.name for p in temp.iterdir()), '' if 'KeyboardInterrupt' in said else said


@with_permissions
def test_the_log_names_a_folder_that_stays(temp, instead, at_the_end, monkeypatch, caplog):
    monkeypatch.setattr(paths.shutil, 'rmtree', lambda *_, **__: None)
    caplog.clear()
    (remove,) = at_the_end
    remove()
    (left,) = [p for p in temp.iterdir() if p.is_dir()]
    (entry,) = caplog.records
    assert entry.levelname == 'WARNING' and str(left) in entry.getMessage()


# ------------------------------------------------------ deleting the thumbnails of faces

@pytest.fixture
def usual(temp):
    """The usual folder with a thumbnail of a photo and one of a face."""
    (temp / NAME / 'faces').mkdir(parents=True)
    (temp / NAME / 'photo.jpg').write_bytes(b'photo')
    (temp / NAME / 'faces' / 'face.jpg').write_bytes(b'face')
    return temp / NAME


def test_only_the_thumbnails_of_faces_are_deleted(usual):
    assert delete_face_thumbnails() is True
    assert [p.name for p in usual.iterdir()] == ['photo.jpg']
    assert delete_face_thumbnails() is False


def test_no_thumbnails_to_delete(temp):
    assert delete_face_thumbnails() is False and list(temp.iterdir()) == []


@with_permissions
@pytest.mark.parametrize('what', [NAME, 'faces'])
def test_thumbnails_behind_a_link_are_not_deleted(temp, tmp_path, usual, what):
    """Someone else could have made the link, to have files of this user deleted."""
    link = usual if what == NAME else usual / 'faces'
    link.rename(tmp_path / 'mine')
    link.symlink_to(tmp_path / 'mine')
    before = snapshot(tmp_path / 'mine')
    with pytest.raises(OSError, match='it is a link') as raised:
        delete_face_thumbnails()
    assert str(link) in str(raised.value)
    assert snapshot(tmp_path / 'mine') == before and link.is_symlink()


@with_permissions
@pytest.mark.parametrize('what', [NAME, 'faces'])
def test_thumbnails_in_a_folder_of_another_user_are_not_deleted(usual, monkeypatch, what):
    theirs, look, before = usual if what == NAME else usual / 'faces', os.lstat, snapshot(usual)

    def lstat(path, **options):
        info = look(path, **options)
        if Path(path) != theirs:
            return info
        return os.stat_result((*info[:4], info.st_uid + 1, *info[5:10]))
    with monkeypatch.context() as patch:
        patch.setattr(os, 'lstat', lstat)
        with pytest.raises(OSError, match='belongs to another user') as raised:
            delete_face_thumbnails()
    assert str(theirs) in str(raised.value) and snapshot(usual) == before


@with_permissions
def test_the_page_deletes_the_thumbnails_in_its_new_folder(temp, instead, client):
    (instead / 'faces').mkdir()
    (instead / 'faces' / 'face.jpg').write_bytes(b'face')
    assert client.post('/api/people/delete').json == {'deleted': True, 'damaged': []}
    assert instead.is_dir() and list(instead.iterdir()) == []
