"""The app's permanent data: where it is, that it survives, and which photo it
belongs to."""

import os
import shutil
import sqlite3
import stat
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from helpers import RAW_SAMPLE, save, scene, snapshot

from curator import paths, store
from curator.brighter import Brighter
from curator.folders import folder_problem, list_images
from curator.paths import data_folder, default_data_folder
from curator.store import StoreError, identity, open_store

no_permissions = pytest.mark.skipif(
    os.name == 'nt' or (hasattr(os, 'geteuid') and os.geteuid() == 0),
    reason='permissions do not restrict this user')


@pytest.fixture
def folder(tmp_path):
    folder = tmp_path / 'photos'
    for seed, name in enumerate(('a.jpg', 'b.jpg', 'c.jpg')):
        save(folder / name, scene(seed, (200, 150)))
    return folder


def file():
    return data_folder() / store.FILE_NAME


def restart():
    """What the app forgets when it stops."""
    store._checked.clear()
    store._notices.clear()


def listed(db, folder):
    return {p.name: p for p in db.photos(folder, list_images(folder))}


def learn(folder):
    """Process a folder: every photo gets a measurement that says which it was."""
    with open_store() as db:
        for photo in listed(db, folder).values():
            photo.identity = photo.identity or identity(photo.path)
            db.save_measurement(photo, 'test', 1, {'was': photo.name})


def known(folder):
    """{name: name it was measured under}, and the marks, both after a restart."""
    restart()
    with open_store() as db:
        photos = listed(db, folder)
        found = {name: db.measurement(photo, 'test', 1) for name, photo in photos.items()}
        return {name: f and f['was'] for name, f in found.items()}, db.marks(folder)


def ignore(folder, *faces, on=True, step='faces:x', version=1):
    """Ignore faces, each a file name and a number."""
    with open_store() as db:
        photos = listed(db, folder)
        db.set_ignored([(photos[name], number) for name, number in faces], step, version, on)


def ignored(folder, step='faces:x', version=1):
    """The ignored faces after a restart, once the folder was listed again."""
    restart()
    with open_store() as db:
        listed(db, folder)
        return db.ignored_faces(folder, step, version)


BOX = (0.1, 0.2, 1 / 1.4, 0.7)


def crop(folder, name, box=BOX):
    with open_store() as db:
        db.set_crop(listed(db, folder)[name], box)


def cropped(folder):
    """The accepted crops after a restart, once the folder was listed again."""
    restart()
    with open_store() as db:
        listed(db, folder)
        return db.crops(folder)


NUMBERS = Brighter(0.1 + 0.2, -4.123456789, -0.5)


def accept_brighter(folder, name, how=NUMBERS):
    with open_store() as db:
        db.set_brighter(listed(db, folder)[name], how)


def brightened(folder):
    """The same as cropped(), for brighter versions."""
    restart()
    with open_store() as db:
        listed(db, folder)
        return db.brighter(folder)


# ---------------------------------------------------------------------- data folder

@pytest.mark.parametrize('system, env, expected', [
    ('darwin', {}, 'home/Library/Application Support/Photo Curator'),
    ('win32', {'LOCALAPPDATA': 'local'}, 'local/Photo Curator'),
    ('win32', {}, 'home/AppData/Local/Photo Curator'),
    ('linux', {}, 'home/.local/share/photo-curator'),
    ('linux', {'XDG_DATA_HOME': os.path.abspath('/xdg')}, os.path.abspath('/xdg') + '/photo-curator'),
    ('linux', {'XDG_DATA_HOME': 'relative'}, 'home/.local/share/photo-curator'),
])
def test_the_usual_place(system, env, expected):
    assert default_data_folder(system, env, 'home') == Path(expected)


def test_another_place(monkeypatch, tmp_path):
    monkeypatch.setenv('PHOTOCURATOR_DATA', str(tmp_path / 'elsewhere'))
    open_store().close()
    assert (tmp_path / 'elsewhere' / store.FILE_NAME).exists()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('PHOTOCURATOR_DATA', 'relative')
    assert data_folder() == Path.cwd() / 'relative'
    monkeypatch.setenv('PHOTOCURATOR_DATA', '')
    assert data_folder() == default_data_folder()


@pytest.mark.skipif(os.name == 'nt', reason='Windows keeps the folder private by where it is')
def test_only_the_user_can_open_it(folder):
    old = os.umask(0)
    try:
        with open_store() as db:
            db.start_run({})
            assert stat.S_IMODE(data_folder().stat().st_mode) == 0o700
            for part in data_folder().iterdir():
                assert stat.S_IMODE(part.stat().st_mode) == 0o600, part
    finally:
        os.umask(old)


@pytest.mark.parametrize('place', ['photos/data', 'photos', 'photos/sub/deeper'])
def test_a_photo_folder_with_the_data_is_refused(folder, client, app, monkeypatch, place):
    monkeypatch.setenv('PHOTOCURATOR_DATA', str(folder.parent / place))
    before = snapshot(folder.parent)
    assert 'PHOTOCURATOR_DATA' in folder_problem(str(folder))
    for step in ('cull', 'dedup', 'rank'):
        response = client.post(f'/api/run/{step}', json={'folder': str(folder)})
        assert response.status_code == 400 and 'more specific folder' in response.json['error']
    assert snapshot(folder.parent) == before


def test_a_folder_with_the_usual_place_is_refused(folder, monkeypatch, tmp_path):
    monkeypatch.delenv('PHOTOCURATOR_DATA')
    monkeypatch.setattr(paths, 'default_data_folder', lambda: tmp_path / 'home' / 'data')
    (tmp_path / 'home').mkdir()
    assert folder_problem(str(tmp_path / 'home')) and folder_problem(str(tmp_path))
    assert folder_problem(str(folder)) is None
    assert not (tmp_path / 'home' / 'data').exists()


# --------------------------------------------------------------------------- format

def test_a_new_file(folder):
    learn(folder)
    assert known(folder) == ({'a.jpg': 'a.jpg', 'b.jpg': 'b.jpg', 'c.jpg': 'c.jpg'}, {})
    assert store.notice() == ''


def test_eight_threads_at_once(folder):
    """All use one store, and all remember the same three photos too."""
    def work(thread):
        known_before = []
        for i in range(50):
            for photo in photos[thread]:
                known_before.append(db.measurement(photo, f'{thread}-{i}', 1))
                db.save_measurement(photo, f'{thread}-{i}', 1, [thread, i, photo.name])
                assert db.measurement(photo, f'{thread}-{i}', 1) == [thread, i, photo.name]
            db.marks(folder)
        return known_before
    with open_store() as db:
        photos = [list(listed(db, folder).values()) for _ in range(8)]
        for photo in sum(photos, []):
            photo.identity = identity(photo.path)
        with ThreadPoolExecutor(8) as pool:
            assert set(sum(pool.map(work, range(8)), [])) == {None}
    restart()
    with open_store() as db:
        assert db._query('SELECT count(*) FROM photo') == [(3,)]
        assert db._query('SELECT count(*) FROM measurement') == [(8 * 50 * 3,)]
        for photo in listed(db, folder).values():
            for thread in range(8):
                for i in range(50):
                    assert db.measurement(photo, f'{thread}-{i}', 1) == [thread, i, photo.name]


def test_an_upgrade_keeps_everything(folder, monkeypatch):
    learn(folder)
    with open_store() as db:
        db.set_mark(folder / 'a.jpg', 'blurry')
    expected = known(folder)
    monkeypatch.setattr(store, 'UPGRADES', [
        *store.UPGRADES, lambda db: db.execute('ALTER TABLE photo ADD COLUMN people INTEGER')])
    assert known(folder) == expected and expected[1] == {'a.jpg': 'blurry'}
    with sqlite3.connect(file()) as db:
        assert db.execute('PRAGMA user_version').fetchone() == (len(store.UPGRADES),)
        assert db.execute('SELECT people FROM photo').fetchall() == [(None,)] * 3
    db.close()


@pytest.mark.parametrize('version', [1, 2, 3, 4])
def test_an_upgrade_from_an_earlier_format(folder, monkeypatch, version):
    """1 is from before people could be ignored, 2 from before crops, 3 from before brighter
    versions, and 4 from before photos could be included or removed."""
    def content(db):
        return [db._query(f'SELECT * FROM {table}') for table in ('photo', 'measurement', 'mark',
                                                                  'run')]
    with monkeypatch.context() as patch:
        patch.setattr(store, 'UPGRADES', store.UPGRADES[:version])
        learn(folder)
        with open_store() as db:
            db.set_mark(folder / 'a.jpg', 'soft')
            db.end_run(db.start_run({'top': 5}), 'finished', 'Done', [{'name': 'a.jpg'}])
            before = content(db)
            assert all(before) and db._query('PRAGMA user_version') == [(version,)]
        if version > 1:
            ignore(folder, ('b.jpg', 3))
        if version > 2:
            crop(folder, 'b.jpg')
    restart()
    with open_store() as db:
        assert content(db) == before and db._query('PRAGMA user_version') == [(5,)]
        before = {'b.jpg': {3}} if version > 1 else {}
        assert db.ignored_faces(folder, 'faces:x', 1) == before
        assert db.crops(folder) == ({'b.jpg': BOX} if version > 2 else {})
        assert db.brighter(folder) == {}
        assert db.decisions(folder) == {}
        db.set_decision(folder / 'c.jpg', 'included')
        assert db.decisions(folder) == {'c.jpg': 'included'}
    ignore(folder, ('a.jpg', 0))
    assert ignored(folder) == {'a.jpg': {0}, **before}
    crop(folder, 'a.jpg')
    assert cropped(folder)['a.jpg'] == BOX
    accept_brighter(folder, 'a.jpg')
    assert brightened(folder) == {'a.jpg': NUMBERS}


def test_a_failed_upgrade_changes_nothing(folder, monkeypatch):
    learn(folder)
    expected = known(folder)

    def fail(db):
        db.execute('DELETE FROM photo')
        db.execute('not SQL')
    with monkeypatch.context() as patch:
        patch.setattr(store, 'UPGRADES', [*store.UPGRADES, fail])
        restart()
        with pytest.raises(StoreError):
            open_store()
    assert known(folder) == expected


def test_data_from_a_newer_version_is_left_alone(folder):
    learn(folder)
    with sqlite3.connect(file()) as db:
        db.execute('PRAGMA user_version = 99')
    db.close()
    before = file().read_bytes()
    for _ in range(2):
        with pytest.raises(StoreError, match='newer version'):
            open_store()
        restart()
    assert file().read_bytes() == before
    assert [p.name for p in data_folder().glob('*damaged*')] == []


@no_permissions
@pytest.mark.parametrize('exists', [False, True])
def test_no_write_permission(folder, monkeypatch, tmp_path, exists):
    monkeypatch.setenv('PHOTOCURATOR_DATA', str(tmp_path / 'locked' / 'data'))
    (tmp_path / 'locked').mkdir()
    if exists:
        learn(folder)
        restart()
    locked = data_folder() if exists else tmp_path / 'locked'
    locked.chmod(0o500)
    try:
        with pytest.raises(StoreError) as error:
            open_store()
        assert str(data_folder()) in str(error.value)
    finally:
        locked.chmod(0o700)


# --------------------------------------------------------------------------- damage

def damage_header(path):
    path.write_bytes(b'this was never a database ' * 100)


def cut_off(path):
    data = path.read_bytes()
    path.write_bytes(data[:len(data) // 2])


def damage_middle(path):
    data = bytearray(path.read_bytes())
    data[4096:-4096] = b'\xff' * (len(data) - 8192)
    path.write_bytes(data)


@pytest.mark.parametrize('damage', [damage_header, cut_off, damage_middle])
def test_a_damaged_file_is_kept(folder, damage):
    learn(folder)
    damage(file())
    damaged = file().read_bytes()
    assert known(folder) == ({'a.jpg': None, 'b.jpg': None, 'c.jpg': None}, {})
    (kept,) = data_folder().glob('*damaged*.db')
    assert kept.read_bytes() == damaged and str(kept) in store.notice()
    learn(folder)
    assert known(folder)[0] == {'a.jpg': 'a.jpg', 'b.jpg': 'b.jpg', 'c.jpg': 'c.jpg'}
    assert store.notice() == ''

    damage_header(file())              # again, within the same second
    known(folder)
    assert len(list(data_folder().glob('*damaged*.db'))) == 2


def test_damage_while_it_is_in_use(folder):
    learn(folder)
    with open_store() as db:
        with pytest.raises(StoreError, match='start again'):
            with db._errors():
                raise sqlite3.DatabaseError('database disk image is malformed')
    damage_middle(file())
    with open_store() as db:                 # without a restart
        assert listed(db, folder)['a.jpg'].identity is None
    assert len(list(data_folder().glob('*damaged*.db'))) == 1


def test_a_full_disk_is_no_damage(folder):
    learn(folder)
    with open_store() as db:
        (pages,), = db._query('PRAGMA page_count')
        db._query(f'PRAGMA max_page_count = {pages}')       # what a full disk looks like
        photo = listed(db, folder)['a.jpg']
        with pytest.raises(StoreError, match='the disk is full'):
            db.save_measurement(photo, 'large', 1, {'x': 'x' * 1_000_000})
        assert db.measurement(photo, 'test', 1) == {'was': 'a.jpg'}
    assert known(folder)[0]['a.jpg'] == 'a.jpg'
    assert not list(data_folder().glob('*damaged*')) and store.notice() == ''


# ----------------------------------------------------------------------- identities

@pytest.fixture
def marked(folder):
    """The photo folder, processed, with a.jpg marked blurry."""
    learn(folder)
    with open_store() as db:
        db.set_mark(folder / 'a.jpg', 'blurry')
    return folder


def test_a_renamed_photo(marked):
    (marked / 'a.jpg').rename(marked / 'z.jpg')
    assert known(marked) == ({'b.jpg': 'b.jpg', 'c.jpg': 'c.jpg', 'z.jpg': 'a.jpg'},
                             {'z.jpg': 'blurry'})


def test_photos_that_swap_names(marked):
    """Renumbering a folder gives a photo the old name of another."""
    for old, new in (('a.jpg', 'x'), ('b.jpg', 'a.jpg'), ('c.jpg', 'b.jpg'), ('x', 'c.jpg')):
        (marked / old).rename(marked / new)
    assert known(marked) == ({'a.jpg': 'b.jpg', 'b.jpg': 'c.jpg', 'c.jpg': 'a.jpg'},
                             {'c.jpg': 'blurry'})


@pytest.mark.parametrize('same_size', [False, True])
def test_a_replaced_photo(marked, same_size):
    size = (marked / 'a.jpg').stat().st_size
    save(marked / 'a.jpg', scene(7, (150, 100)))
    if same_size:
        with (marked / 'a.jpg').open('ab') as f:
            f.write(b'\0' * (size - f.tell()))
        assert (marked / 'a.jpg').stat().st_size == size
    assert known(marked) == ({'a.jpg': None, 'b.jpg': 'b.jpg', 'c.jpg': 'c.jpg'}, {})


def test_a_copy(marked):
    shutil.copy2(marked / 'a.jpg', marked / 'copy.jpg')
    with open_store() as db:
        copy = listed(db, marked)['copy.jpg']
        assert copy.identity is None         # there was no reason to read it yet
        copy.identity = identity(copy.path)
        db.add(copy)
    assert known(marked) == ({'a.jpg': 'a.jpg', 'b.jpg': 'b.jpg', 'c.jpg': 'c.jpg',
                              'copy.jpg': 'a.jpg'}, {'a.jpg': 'blurry'})


def test_a_touched_photo(marked):
    os.utime(marked / 'a.jpg', (1, 1))
    assert known(marked) == ({'a.jpg': 'a.jpg', 'b.jpg': 'b.jpg', 'c.jpg': 'c.jpg'},
                             {'a.jpg': 'blurry'})


def test_a_moved_folder_keeps_its_measurements_only(marked):
    moved = marked.rename(marked.with_name('moved'))
    learnt = {}
    with open_store() as db:
        for photo in listed(db, moved).values():
            photo.identity = identity(photo.path)
            learnt[photo.name] = db.measurement(photo, 'test', 1)['was']
        assert db.marks(moved) == {}
    assert learnt == {'a.jpg': 'a.jpg', 'b.jpg': 'b.jpg', 'c.jpg': 'c.jpg'}


def test_a_photo_that_comes_back(marked, tmp_path):
    """Such as on a card that was not inserted."""
    (marked / 'a.jpg').rename(tmp_path / 'away.jpg')
    assert known(marked)[1] == {'a.jpg': 'blurry'}
    (tmp_path / 'away.jpg').rename(marked / 'a.jpg')
    assert known(marked)[0]['a.jpg'] == 'a.jpg'
    assert known(marked)[1] == {'a.jpg': 'blurry'}


def test_nothing_is_read_when_nothing_changed(marked, monkeypatch):
    monkeypatch.setattr(store, 'identity', None)
    save(marked / 'new.jpg', scene(9))
    assert known(marked)[1] == {'a.jpg': 'blurry'}


def test_raw_files_that_differ_only_in_their_preview(tmp_path):
    data = bytearray(RAW_SAMPLE.read_bytes())
    preview = data.index(b'\xff\xd8\xff')
    a, b, c = (tmp_path / f'{name}.rw2' for name in 'abc')
    a.write_bytes(data)
    b.write_bytes(data)
    data[preview + 500_000] ^= 1
    c.write_bytes(data)
    assert identity(a) == identity(b) != identity(c)


@pytest.mark.parametrize('size', [0, 10, 3 << 20, (8 << 20) + 1])
def test_large_raw_files_are_sampled(tmp_path, size):
    data = bytearray(size)
    path = tmp_path / 'a.dng'
    path.write_bytes(data)
    found = {identity(path)}
    places = [p for p in (0, size // 2, size - 1) if 0 <= p < size]
    for place in places:
        data[place] = 1
        path.write_bytes(data)
        found.add(identity(path))
        data[place] = 0
    path.write_bytes(data + b'\0')
    found.add(identity(path))
    assert len(found) == len(set(places)) + 2


def test_the_kind_of_file_counts(tmp_path):
    """The same bytes are read differently as RAW and as TIFF."""
    for name in ('a.dng', 'a.tif', 'a.heic', 'b.jpg'):
        (tmp_path / name).write_bytes(b'the same')
    assert len({identity(p) for p in tmp_path.iterdir()}) == 3


@pytest.mark.skipif(os.name == 'nt' or os.uname().sysname == 'Darwin',
                    reason='file names are always valid Unicode here')
def test_a_name_that_is_not_unicode(folder):
    odd = os.fsdecode(b'\xff.jpg')
    (folder / 'a.jpg').rename(folder / odd)
    learn(folder)
    with open_store() as db:
        db.set_mark(folder / odd, 'soft')
    assert known(folder) == ({'b.jpg': 'b.jpg', 'c.jpg': 'c.jpg', odd: odd}, {odd: 'soft'})


# -------------------------------------------------------------------- ignored faces

@pytest.fixture
def with_ignored(folder):
    """The photo folder, processed, with two faces in a.jpg and one in b.jpg ignored."""
    learn(folder)
    ignore(folder, ('a.jpg', 0), ('a.jpg', 2), ('b.jpg', 1))
    return folder


def test_ignoring_and_undoing(with_ignored):
    assert ignored(with_ignored) == {'a.jpg': {0, 2}, 'b.jpg': {1}}
    ignore(with_ignored, ('a.jpg', 0), ('c.jpg', 5))               # one of them again
    assert ignored(with_ignored) == {'a.jpg': {0, 2}, 'b.jpg': {1}, 'c.jpg': {5}}
    ignore(with_ignored, ('a.jpg', 0), ('b.jpg', 1), ('b.jpg', 7), on=False)
    assert ignored(with_ignored) == {'a.jpg': {2}, 'c.jpg': {5}}


def test_ignored_faces_of_another_model_or_version(with_ignored):
    assert ignored(with_ignored, step='faces:y') == ignored(with_ignored, version=2) == {}
    ignore(with_ignored, ('a.jpg', 0), ('c.jpg', 4), version=2)
    ignore(with_ignored, ('a.jpg', 0), version=2, on=False)
    assert ignored(with_ignored) == {'a.jpg': {0, 2}, 'b.jpg': {1}}
    assert ignored(with_ignored, version=2) == {'c.jpg': {4}}


def test_ignored_faces_in_a_renamed_photo(with_ignored):
    (with_ignored / 'a.jpg').rename(with_ignored / 'z.jpg')
    assert ignored(with_ignored) == {'z.jpg': {0, 2}, 'b.jpg': {1}}


def test_ignored_faces_in_a_photo_that_was_edited(with_ignored):
    save(with_ignored / 'a.jpg', scene(7, (150, 100)))
    assert ignored(with_ignored) == {'b.jpg': {1}}
    with open_store() as db:
        assert db._query('SELECT count(*) FROM ignored_face') == [(1,)]


def test_ignored_faces_do_not_count_in_another_folder(with_ignored, tmp_path):
    copy = tmp_path / 'copy'
    shutil.copytree(with_ignored, copy)
    learn(copy)
    assert ignored(copy) == {} and ignored(with_ignored) == {'a.jpg': {0, 2}, 'b.jpg': {1}}
    ignore(copy, ('b.jpg', 1))
    ignore(copy, ('b.jpg', 1), on=False)
    assert ignored(with_ignored) == {'a.jpg': {0, 2}, 'b.jpg': {1}}


@pytest.mark.parametrize('on', [True, False])
def test_ignoring_all_faces_or_none(with_ignored, on):
    """The last photo was replaced and measured again since its faces were found."""
    with open_store() as db:
        before = listed(db, with_ignored)
        save(with_ignored / 'c.jpg', scene(7, (150, 100)))
        learn(with_ignored)
        faces = [(before['a.jpg'], 0), (before['b.jpg'], 3), (before['c.jpg'], 0)]
        with pytest.raises(StoreError, match='c.jpg has changed'):
            db.set_ignored(faces, 'faces:x', 1, on)
    assert ignored(with_ignored) == {'a.jpg': {0, 2}, 'b.jpg': {1}}


def test_ignoring_after_the_data_folder_was_deleted(with_ignored):
    with open_store() as db:
        photos = listed(db, with_ignored)
    shutil.rmtree(data_folder())
    (with_ignored / 'b.jpg').unlink()
    with open_store() as db:
        db.set_ignored([(photos['a.jpg'], 1)], 'faces:x', 1, True)
        with pytest.raises(StoreError, match='b.jpg has changed'):
            db.set_ignored([(photos['b.jpg'], 1)], 'faces:x', 1, True)
    assert ignored(with_ignored) == {'a.jpg': {1}}


# ---------------------------------------------------------------------- accepted crops

@pytest.fixture
def with_crop(folder):
    learn(folder)
    crop(folder, 'a.jpg')
    return folder


def test_accepting_and_undoing_a_crop(with_crop):
    assert cropped(with_crop) == {'a.jpg': BOX}             # exactly the same numbers
    crop(with_crop, 'a.jpg', (0.0, 0.0, 0.5, 1.0))
    crop(with_crop, 'b.jpg')
    assert cropped(with_crop) == {'a.jpg': (0.0, 0.0, 0.5, 1.0), 'b.jpg': BOX}
    crop(with_crop, 'a.jpg', None)
    crop(with_crop, 'c.jpg', None)
    assert cropped(with_crop) == {'b.jpg': BOX}


def test_the_crop_of_a_renamed_photo(with_crop):
    (with_crop / 'a.jpg').rename(with_crop / 'z.jpg')
    assert cropped(with_crop) == {'z.jpg': BOX}


def test_the_crop_of_a_photo_that_was_edited_or_replaced(with_crop):
    save(with_crop / 'a.jpg', scene(7, (150, 100)))
    assert cropped(with_crop) == {}
    learn(with_crop)
    crop(with_crop, 'b.jpg')
    (with_crop / 'c.jpg').replace(with_crop / 'b.jpg')
    assert cropped(with_crop) == {}


def test_a_copy_is_not_cropped(with_crop, tmp_path):
    shutil.copy2(with_crop / 'a.jpg', with_crop / 'copy.jpg')
    shutil.copytree(with_crop, tmp_path / 'other')
    learn(with_crop), learn(tmp_path / 'other')
    assert cropped(with_crop) == {'a.jpg': BOX} and cropped(tmp_path / 'other') == {}


@pytest.mark.parametrize('change', [
    lambda path: save(path, scene(7, (150, 100))), lambda path: path.unlink()],
    ids=['edited', 'gone'])
def test_a_crop_for_a_photo_that_was_changed_meanwhile(with_crop, change):
    with open_store() as db:
        photo = listed(db, with_crop)['b.jpg']
        change(with_crop / 'b.jpg')
        with pytest.raises(StoreError, match='b.jpg has changed'):
            db.set_crop(photo, BOX)
    assert cropped(with_crop) == {'a.jpg': BOX}


def test_accepting_after_the_data_folder_was_deleted(with_crop):
    with open_store() as db:
        photo = listed(db, with_crop)['a.jpg']
    shutil.rmtree(data_folder())
    restart()
    with open_store() as db:
        db.set_crop(photo, BOX)
    assert cropped(with_crop) == {'a.jpg': BOX}


def test_deleting_measurements_keeps_crops(with_crop):
    with open_store() as db:
        db.delete_measurements('')
    assert cropped(with_crop) == {'a.jpg': BOX}


# ----------------------------------------------------------- accepted brighter versions

@pytest.fixture
def with_brighter(folder):
    learn(folder)
    accept_brighter(folder, 'a.jpg')
    return folder


def test_accepting_and_undoing_a_brighter_version(with_brighter):
    assert brightened(with_brighter) == {'a.jpg': NUMBERS}  # exactly the same numbers
    crop(with_brighter, 'a.jpg')
    other = Brighter(1.0, -5.0, -0.5)
    accept_brighter(with_brighter, 'a.jpg', other), accept_brighter(with_brighter, 'b.jpg')
    assert brightened(with_brighter) == {'a.jpg': other, 'b.jpg': NUMBERS}
    accept_brighter(with_brighter, 'a.jpg', None), accept_brighter(with_brighter, 'c.jpg', None)
    assert brightened(with_brighter) == {'b.jpg': NUMBERS}
    assert cropped(with_brighter) == {'a.jpg': BOX}
    accept_brighter(with_brighter, 'a.jpg'), crop(with_brighter, 'a.jpg', None)
    assert set(brightened(with_brighter)) == {'a.jpg', 'b.jpg'} and cropped(with_brighter) == {}


def kept(folder):
    restart()
    with open_store() as db:
        listed(db, folder)
        return db.kept_as_they_are(folder)


def test_keeping_photos_as_they_are(with_brighter):
    assert kept(with_brighter) == set()
    accept_brighter(with_brighter, 'a.jpg', None), accept_brighter(with_brighter, 'b.jpg', None)
    assert kept(with_brighter) == {'a.jpg', 'b.jpg'} and brightened(with_brighter) == {}
    accept_brighter(with_brighter, 'a.jpg')
    assert kept(with_brighter) == {'b.jpg'} and brightened(with_brighter) == {'a.jpg': NUMBERS}
    (with_brighter / 'b.jpg').rename(with_brighter / 'z.jpg')
    assert kept(with_brighter) == {'z.jpg'}
    shutil.copy2(with_brighter / 'z.jpg', with_brighter / 'copy.jpg')
    learn(with_brighter)
    assert kept(with_brighter) == {'z.jpg'}
    save(with_brighter / 'z.jpg', scene(7, (150, 100)))
    assert kept(with_brighter) == set()


def test_the_brighter_version_of_a_renamed_photo(with_brighter):
    (with_brighter / 'a.jpg').rename(with_brighter / 'z.jpg')
    assert brightened(with_brighter) == {'z.jpg': NUMBERS}


def test_the_brighter_version_of_a_photo_that_was_edited_or_replaced(with_brighter):
    save(with_brighter / 'a.jpg', scene(7, (150, 100)))
    assert brightened(with_brighter) == {}
    learn(with_brighter)
    accept_brighter(with_brighter, 'b.jpg')
    (with_brighter / 'c.jpg').replace(with_brighter / 'b.jpg')
    assert brightened(with_brighter) == {}


def test_a_copy_is_not_brightened(with_brighter, tmp_path):
    shutil.copy2(with_brighter / 'a.jpg', with_brighter / 'copy.jpg')
    shutil.copytree(with_brighter, tmp_path / 'other')
    learn(with_brighter), learn(tmp_path / 'other')
    assert brightened(with_brighter) == {'a.jpg': NUMBERS}
    assert brightened(tmp_path / 'other') == {}


def test_a_brighter_version_of_a_photo_that_was_changed_meanwhile(with_brighter):
    with open_store() as db:
        photo = listed(db, with_brighter)['b.jpg']
        save(with_brighter / 'b.jpg', scene(7, (150, 100)))
        with pytest.raises(StoreError, match='b.jpg has changed'):
            db.set_brighter(photo, NUMBERS)
        db.delete_measurements('')
    assert brightened(with_brighter) == {'a.jpg': NUMBERS}


# --------------------------------------------------------------------------- #
#  Included and removed photos
# --------------------------------------------------------------------------- #
def decided(folder):
    """The decisions after a restart, once the folder was listed again."""
    restart()
    with open_store() as db:
        listed(db, folder)
        return db.decisions(folder)


def decide(folder, name, choice):
    with open_store() as db:
        db.set_decision(folder / name, choice)


def test_a_decision_is_remembered_and_the_later_one_counts(folder):
    learn(folder)
    decide(folder, 'a.jpg', 'included')
    decide(folder, 'b.jpg', 'removed')
    assert decided(folder) == {'a.jpg': 'included', 'b.jpg': 'removed'}
    decide(folder, 'a.jpg', 'removed')
    decide(folder, 'b.jpg', None)
    assert decided(folder) == {'a.jpg': 'removed'}
    decide(folder, 'b.jpg', None)                # nothing to take back
    assert decided(folder) == {'a.jpg': 'removed'}


def test_a_decision_needs_no_measurement_first(folder):
    decide(folder, 'a.jpg', 'included')
    assert decided(folder) == {'a.jpg': 'included'}
    decide(folder, 'gone.jpg', 'included')       # no such photo: nothing is saved
    assert decided(folder) == {'a.jpg': 'included'}


def test_a_decision_is_not_a_mark(folder):
    learn(folder)
    with open_store() as db:
        db.set_mark(folder / 'a.jpg', 'blurry')
        db.set_decision(folder / 'a.jpg', 'included')
        assert db.marks(folder) == {'a.jpg': 'blurry'}
        db.set_decision(folder / 'a.jpg', None)
        assert db.marks(folder) == {'a.jpg': 'blurry'} and db.decisions(folder) == {}


def test_only_another_choice_is_refused(folder):
    learn(folder)
    with open_store() as db, pytest.raises(StoreError):
        db.set_decision(folder / 'a.jpg', 'kept')
    assert decided(folder) == {}


def test_restoring_takes_back_the_removals_of_one_folder(folder, tmp_path):
    other = tmp_path / 'other'
    save(other / 'a.jpg', scene(9, (200, 150)))
    for where, name, choice in ((folder, 'a.jpg', 'removed'), (folder, 'b.jpg', 'included'),
                                (folder, 'c.jpg', 'removed'), (other, 'a.jpg', 'removed')):
        decide(where, name, choice)
    with open_store() as db:
        db.restore(folder)
    assert decided(folder) == {'b.jpg': 'included'} and decided(other) == {'a.jpg': 'removed'}


def test_a_renamed_photo_keeps_its_decision_and_a_replaced_one_loses_it(folder):
    learn(folder)
    decide(folder, 'a.jpg', 'included')
    decide(folder, 'b.jpg', 'removed')
    (folder / 'a.jpg').rename(folder / 'renamed.jpg')
    save(folder / 'b.jpg', scene(7, (200, 150)))
    assert decided(folder) == {'renamed.jpg': 'included'}
