"""The app's own permanent data: measurements, manual marks, the photos that the user included or
removed, and run records.

Everything is in one SQLite file in the data folder. The page and the command
line can use it at the same time: every photo is a short transaction of its own.
"""

import hashlib
import json
import logging
import os
import sqlite3
import threading
import time
from contextlib import contextmanager
from dataclasses import astuple, dataclass
from pathlib import Path
from typing import Optional

from . import paths
from .brighter import Brighter
from .images import is_heif, is_raw

logger = logging.getLogger(__name__)

FILE_NAME = 'photo-curator.db'
TIERS = ('sharp', 'soft', 'blurry')
INCLUDED, REMOVED = CHOICES = ('included', 'removed')      # what the user can decide about a photo
_WAIT = 10       # seconds, for another program that is writing


class StoreError(Exception):
    """The saved data can't be used. The message is meant for the user."""


# --------------------------------------------------------------------------- #
#  Format
# --------------------------------------------------------------------------- #
def _format_1(db):
    # A photo is a file in a folder. Its name is NULL only within a transaction,
    # while photos swap names.
    db.execute('''CREATE TABLE photo (
        id INTEGER PRIMARY KEY, folder TEXT NOT NULL, name TEXT,
        size INTEGER NOT NULL, mtime INTEGER NOT NULL, identity TEXT NOT NULL,
        UNIQUE (folder, name))''')
    # Belongs to the content, so exact copies share it.
    db.execute('''CREATE TABLE measurement (
        identity TEXT NOT NULL, step TEXT NOT NULL, version INTEGER NOT NULL,
        "values" TEXT NOT NULL, PRIMARY KEY (identity, step))''')
    db.execute('''CREATE TABLE mark (
        photo INTEGER PRIMARY KEY REFERENCES photo (id) ON DELETE CASCADE,
        tier TEXT NOT NULL CHECK (tier IN ('sharp', 'soft', 'blurry')))''')
    db.execute('''CREATE TABLE run (
        id INTEGER PRIMARY KEY, started TEXT NOT NULL, ended TEXT,
        outcome TEXT NOT NULL, message TEXT NOT NULL DEFAULT '',
        settings TEXT NOT NULL, decisions TEXT NOT NULL DEFAULT '[]')''')


def _format_2(db):
    # A face that the user ignored. Its number only means something together with the
    # version of the step that found it.
    db.execute('''CREATE TABLE ignored_face (
        photo INTEGER NOT NULL REFERENCES photo (id) ON DELETE CASCADE,
        step TEXT NOT NULL, version INTEGER NOT NULL, number INTEGER NOT NULL,
        PRIMARY KEY (photo, step, version, number))''')


def _format_3(db):
    # A crop that the user accepted, as fractions of the upright photo.
    db.execute('''CREATE TABLE crop (
        photo INTEGER PRIMARY KEY REFERENCES photo (id) ON DELETE CASCADE,
        "left" REAL NOT NULL, top REAL NOT NULL, width REAL NOT NULL, height REAL NOT NULL)''')


def _format_4(db):
    # A brighter version that the user accepted: the numbers of a brighter.Brighter. Without
    # numbers, the user keeps the photo as it is.
    db.execute('''CREATE TABLE brighter (
        photo INTEGER PRIMARY KEY REFERENCES photo (id) ON DELETE CASCADE,
        stops REAL, dark REAL, light REAL)''')


def _format_5(db):
    # What the user decided about a photo: it is always in the selection, or never. One row per
    # photo, so a later decision replaces the earlier one.
    db.execute('''CREATE TABLE decision (
        photo INTEGER PRIMARY KEY REFERENCES photo (id) ON DELETE CASCADE,
        choice TEXT NOT NULL CHECK (choice IN ('included', 'removed')))''')


# UPGRADES[n] turns format n into n + 1. Never change one that was released.
UPGRADES = [_format_1, _format_2, _format_3, _format_4, _format_5]


def _upgrade(db):
    db.execute('BEGIN IMMEDIATE')
    try:
        (version,), = db.execute('PRAGMA user_version')
        for upgrade in UPGRADES[version:]:
            upgrade(db)
        if version < len(UPGRADES):
            db.execute(f'PRAGMA user_version = {len(UPGRADES)}')
        db.execute('COMMIT')
    except BaseException:
        if db.in_transaction:
            db.execute('ROLLBACK')
        raise


# --------------------------------------------------------------------------- #
#  Opening
# --------------------------------------------------------------------------- #
_open_lock = threading.Lock()
_checked = set()       # files that were found to be fine since the app started
_suspect = set()       # files that turned out to be damaged while in use
_notices = {}          # file: what the user has to know about it


def notice():
    """What the user has to know about the saved data, or ''."""
    return _notices.get(paths.data_folder() / FILE_NAME, '')


def _is_damage(error):
    """True if the file itself is damaged, and not, say, the disk full. Those
    other errors are OperationalError, a subclass."""
    text = str(error)
    return type(error) is sqlite3.DatabaseError and ('malformed' in text
                                                     or 'not a database' in text)


def _explain(error):
    text = getattr(error, 'strerror', None) or str(error)
    for sign, meaning in (('locked', 'another program is using it'),
                          ('disk is full', 'the disk is full'),
                          ('readonly', 'there is no permission to write to it'),
                          ('unable to open', 'its files cannot be opened or written to')):
        if sign in text:
            return meaning
    return text


def _create_private(file):
    try:
        os.close(os.open(file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    except FileExistsError:
        pass


@contextmanager
def _only_one_program(folder):
    """Keep other programs from opening the data at the same time. An empty
    database serves as the lock, because the system frees it after a crash."""
    file = folder / 'photo-curator.lock'
    _create_private(file)
    lock = sqlite3.connect(file, timeout=_WAIT, isolation_level=None)
    try:
        lock.execute('BEGIN EXCLUSIVE')
        yield
    finally:
        lock.close()


def _version(file):
    """The format of the file, read without any chance of changing it."""
    db = sqlite3.connect(f'{file.as_uri()}?mode=ro', uri=True, timeout=_WAIT)
    try:
        (version,), = db.execute('PRAGMA user_version')
    finally:
        db.close()
    if version > len(UPGRADES):
        raise StoreError('Your saved data comes from a newer version of Photo Curator. Please '
                         f'use that version, or a newer one. Nothing was changed in {file.parent}')
    return version


def _connect(file):
    # Store lets only one thread in at a time.
    db = sqlite3.connect(f'{file.as_uri()}?mode=rw', uri=True, timeout=_WAIT,
                         isolation_level=None, check_same_thread=False)
    try:
        db.execute('PRAGMA journal_mode = WAL')
        db.execute('PRAGMA synchronous = NORMAL')
        db.execute('PRAGMA foreign_keys = ON')
        db.execute('BEGIN IMMEDIATE')       # fails here if the data can't be written
        db.execute('ROLLBACK')
        return db
    except BaseException:
        db.close()
        raise


def _connect_and_check(file):
    _version(file)
    db = _connect(file)
    try:
        check = 'integrity_check' if file in _suspect else 'quick_check'
        (result,), = db.execute(f'PRAGMA {check}(1)')
        if result != 'ok':
            raise sqlite3.DatabaseError(f'malformed: {result}')
        _upgrade(db)
        return db
    except BaseException:
        db.close()
        raise


def _set_aside(file):
    """Rename the damaged file. It is never deleted: it may hold manual marks."""
    name, n = f'{file.stem}-damaged-{time.strftime("%Y-%m-%d-%H%M%S")}', 1
    while True:
        kept = file.with_name(f'{name}{"" if n == 1 else f"-{n}"}.db')
        if not kept.exists():
            break
        n += 1
    # The log first: a new file must never find the log of the old one.
    for suffix in ('-wal', '-shm', ''):
        part = Path(f'{file}{suffix}')
        if part.exists():
            part.rename(f'{kept}{suffix}')
    logger.warning(f'The saved data was damaged. Kept as {kept}')
    _notices[file] = ('Your saved data was damaged, so Photo Curator started with empty data. '
                      f'The damaged file was kept: {kept}')


def open_store():
    """Open the saved data, and create or upgrade it if needed. Several threads can
    use it, and all have to be done before it is closed. Raises StoreError.

    Creates the data folder, so check first that it isn't in the photo folder."""
    folder = paths.data_folder()
    file = folder / FILE_NAME
    try:
        with _open_lock:
            if file in _checked and file not in _suspect and file.exists():
                try:
                    if _version(file) == len(UPGRADES):
                        return Store(_connect(file), file)
                except sqlite3.DatabaseError as e:
                    if not _is_damage(e):
                        raise
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            with _only_one_program(folder):
                _create_private(file)
                try:
                    db = _connect_and_check(file)
                except sqlite3.DatabaseError as e:
                    if not _is_damage(e):
                        raise
                    _set_aside(file)
                    _create_private(file)
                    db = _connect_and_check(file)
                _checked.add(file)
                _suspect.discard(file)
                return Store(db, file)
    except (OSError, sqlite3.Error) as e:
        raise StoreError(f"Photo Curator can't use its data folder {folder}: "
                         f'{_explain(e)}') from e


# --------------------------------------------------------------------------- #
#  Photos
# --------------------------------------------------------------------------- #
_SAMPLE = 1 << 20


def identity(path):
    """Tells photos apart by their content, whatever their name is.

    For RAW files, samples are enough: they aren't edited in place, and reading
    them completely would take minutes for a camera card. The kind of file is
    part of it, because it decides how the content is read."""
    digest = hashlib.sha256()
    with open(path, 'rb') as f:
        if is_raw(path):
            size = os.fstat(f.fileno()).st_size
            digest.update(str(size).encode())
            for start in (0, (size - _SAMPLE) // 2, size - _SAMPLE):
                f.seek(max(0, start))
                digest.update(f.read(_SAMPLE))
        else:
            while True:
                part = f.read(_SAMPLE)
                if not part:
                    break
                digest.update(part)
    kind = 'raw' if is_raw(path) else 'heif' if is_heif(path) else 'image'
    return f'{kind}:{digest.hexdigest()}'


@dataclass
class Photo:
    """A photo as it was when its folder was listed."""
    path: Path
    size: int
    mtime: int
    identity: Optional[str] = None      # None until it is needed
    saved: bool = False                 # the store knows this file

    @property
    def name(self):
        return self.path.name

    def is_unchanged(self):
        """False if the file is another one by now. Raises OSError if it is gone."""
        info = os.stat(self.path)
        return (info.st_size, info.st_mtime_ns) == (self.size, self.mtime)


def _to_db(text):
    """Names that aren't valid Unicode, possible on Linux, are kept as bytes."""
    try:
        text.encode()
        return text
    except UnicodeEncodeError:
        return os.fsencode(text)


def _from_db(value):
    return os.fsdecode(value) if isinstance(value, bytes) else value


def _now():
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())


class Store:
    """An open connection to the saved data, for one or more threads."""

    def __init__(self, db, file):
        self._db, self._file = db, file
        self._lock = threading.Lock()        # held for each query and each transaction
        self._refused = []                   # why, for each time another program was in the way

    def close(self):
        self._db.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    @contextmanager
    def _errors(self):
        try:
            yield
        except sqlite3.Error as e:
            if _is_damage(e):
                _suspect.add(self._file)
                raise StoreError(
                    f'Your saved data in {self._file.parent} is damaged. Please start again: Photo '
                    'Curator then keeps the damaged file and starts with empty data') from e
            raise StoreError(f"Photo Curator can't use its data folder {self._file.parent}: "
                             f'{_explain(e)}') from e

    @contextmanager
    def _alone(self):
        """Let one thread in at a time. If another program is in its way for too long, the
        threads that waited behind it fail too, or each of them would wait as long."""
        before = len(self._refused)
        with self._lock:
            if len(self._refused) > before:
                raise StoreError(self._refused[-1])
            try:
                with self._errors():
                    yield
            except StoreError as e:
                if 'locked' in str(e.__cause__):
                    self._refused.append(str(e))
                raise

    def _query(self, sql, *values):
        with self._alone():
            return self._db.execute(sql, values).fetchall()

    @contextmanager
    def _transaction(self):
        with self._alone():
            self._db.execute('BEGIN IMMEDIATE')
            try:
                yield self._db
                self._db.execute('COMMIT')
            except BaseException:
                if self._db.in_transaction:
                    self._db.execute('ROLLBACK')
                raise

    def check_writable(self):
        """Raises StoreError if nothing can be saved."""
        with self._transaction() as db:
            db.execute(f'PRAGMA user_version = {len(UPGRADES)}')      # as it is

    # ------------------------------------------------------------------ photos
    def photos(self, folder, paths):
        """The photos at `paths`, all those in `folder`, with their identity if
        it is known. A file under a new name takes over the row, and so the mark,
        of a file that is gone and had the same content."""
        photos = {}
        for path in map(Path, paths):
            try:
                info = os.stat(path)
            except OSError:            # gone since the folder was listed
                continue
            photos[path.name] = Photo(path, info.st_size, info.st_mtime_ns)
        identities = {}
        while True:
            unclear = self._match(_folder_key(folder), photos, identities)
            if not unclear:
                return list(photos.values())
            for photo in unclear:      # not in the transaction: it can take long
                try:
                    found = identity(photo.path)
                    identities[photo.name] = found if photo.is_unchanged() else None
                except OSError:
                    identities[photo.name] = None

    def _match(self, folder, photos, identities):
        """Connect photos to their rows. Returns those whose identity is needed
        first: renaming keeps the size, so only equal sizes have to be compared."""
        with self._transaction() as db:
            loose, free = dict(photos), []        # photos without a row, and the reverse
            for row in db.execute('SELECT id, name, size, mtime, identity FROM photo '
                                  'WHERE folder = ? ORDER BY name', (folder,)).fetchall():
                photo = photos.get(_from_db(row[1]))
                if photo and row[2:4] == (photo.size, photo.mtime):
                    photo.identity, photo.saved = row[4], True
                    del loose[photo.name]
                else:
                    free.append(row)
            sizes = {row[2] for row in free}
            unclear = [p for p in loose.values() if p.size in sizes and p.name not in identities]
            if unclear:
                return unclear

            matches = []
            for own_name in (True, False):        # a photo that was only touched goes first
                for photo in list(loose.values()):
                    photo.identity = identities.get(photo.name)
                    for row in free:
                        if row[4] == photo.identity and (not own_name
                                                         or _from_db(row[1]) == photo.name):
                            matches.append((row[0], photo))
                            free.remove(row)
                            del loose[photo.name]
                            break
            # Replaced by another photo: what the user said about the old one goes too.
            db.executemany('DELETE FROM photo WHERE id = ?',
                           [(row[0],) for row in free if _from_db(row[1]) in photos])
            db.executemany('UPDATE photo SET name = NULL WHERE id = ?',
                           [(row_id,) for row_id, _ in matches])
            for row_id, photo in matches:
                db.execute('UPDATE photo SET name = ?, size = ?, mtime = ? WHERE id = ?',
                           (_to_db(photo.name), photo.size, photo.mtime, row_id))
                photo.saved = True
        return []

    def _add(self, db, photo):
        folder, name = _folder_key(photo.path.parent), _to_db(photo.name)
        db.execute('DELETE FROM photo WHERE folder = ? AND name = ? AND identity <> ?',
                   (folder, name, photo.identity))
        db.execute('INSERT INTO photo (folder, name, size, mtime, identity) VALUES (?, ?, ?, ?, ?) '
                   'ON CONFLICT (folder, name) DO UPDATE SET size = excluded.size, '
                   'mtime = excluded.mtime',
                   (folder, name, photo.size, photo.mtime, photo.identity))

    def add(self, photo):
        """Remember a photo whose identity was found out."""
        if not photo.saved:
            with self._transaction() as db:
                self._add(db, photo)
            photo.saved = True

    # ------------------------------------------------------------ measurements
    def measurement(self, photo, step, version):
        """What this version of a step measured for the photo, or None."""
        rows = self._query('SELECT "values" FROM measurement WHERE identity = ? AND step = ? '
                           'AND version = ?', photo.identity, step, version)
        return json.loads(rows[0][0]) if rows else None

    def save_measurement(self, photo, step, version, values):
        with self._transaction() as db:
            if not photo.saved:
                self._add(db, photo)
            db.execute('INSERT OR REPLACE INTO measurement VALUES (?, ?, ?, ?)',
                       (photo.identity, step, version, json.dumps(values)))
        photo.saved = True

    def delete_measurements(self, prefix):
        """Delete what every step whose name starts with `prefix` measured, and which
        of the faces it found are ignored, and leave no trace of it in the files.
        Returns how many there were."""
        self._query('PRAGMA secure_delete = ON')
        with self._transaction() as db:
            count = sum(db.execute(f'DELETE FROM {table} WHERE substr(step, 1, ?) = ?',
                                   (len(prefix), prefix)).rowcount
                        for table in ('measurement', 'ignored_face'))
        # Rows that were replaced earlier can still be in unused parts of the file,
        # so write it anew, and then empty the log.
        self._query('VACUUM')
        ((busy, _, _),) = self._query('PRAGMA wal_checkpoint(TRUNCATE)')
        if busy:
            raise StoreError(f'Another program is using the saved data in {self._file.parent}, so '
                             'traces of what was deleted can still be in there')
        return count

    # ------------------------------------------------------------------- marks
    def marks(self, folder):
        """{file name: tier} of the tiers that the user set by hand."""
        return {_from_db(name): tier for name, tier in self._query(
            'SELECT name, tier FROM mark JOIN photo ON photo.id = mark.photo WHERE folder = ?',
            _folder_key(folder))}

    def _known(self, path):
        """(folder, name) of the row of the photo at this path, which is added if the store doesn't
        know the file yet, or None if the photo is gone."""
        path = Path(path)
        where = _folder_key(path.parent), _to_db(path.name)
        if not self._query('SELECT id FROM photo WHERE folder = ? AND name = ?', *where):
            try:         # never measured, or the data folder was deleted in the meantime
                info = os.stat(path)
                self.add(Photo(path, info.st_size, info.st_mtime_ns, identity(path)))
            except OSError:
                return None
        return where

    def set_mark(self, path, tier):
        where = self._known(path)
        if where:
            with self._transaction() as db:
                db.execute('INSERT OR REPLACE INTO mark SELECT id, ? FROM photo '
                           'WHERE folder = ? AND name = ?', (tier, *where))

    # --------------------------------------------------------------- decisions
    def decisions(self, folder):
        """{file name: INCLUDED or REMOVED} of the photos that the user decided about."""
        return {_from_db(name): choice for name, choice in self._query(
            'SELECT name, choice FROM decision JOIN photo ON photo.id = decision.photo '
            'WHERE folder = ?', _folder_key(folder))}

    def set_decision(self, path, choice):
        """Remember that the user included or removed the photo at this path, in place of what
        was decided about it before, or with None that nothing is decided about it any more."""
        where = self._known(path)
        if where:
            with self._transaction() as db:
                if choice is None:
                    db.execute('DELETE FROM decision WHERE photo IN (SELECT id FROM photo '
                               'WHERE folder = ? AND name = ?)', where)
                else:
                    db.execute('INSERT OR REPLACE INTO decision SELECT id, ? FROM photo '
                               'WHERE folder = ? AND name = ?', (choice, *where))

    def restore(self, folder):
        """No photo of this folder is removed any more. Those that are included stay so."""
        with self._transaction() as db:
            db.execute('DELETE FROM decision WHERE choice = ? AND photo IN '
                       '(SELECT id FROM photo WHERE folder = ?)', (REMOVED, _folder_key(folder)))

    def ignored_faces(self, folder, step, version):
        """{file name: the numbers of its ignored faces}, of the faces that this version
        of a step found."""
        ignored = {}
        for name, number in self._query(
                'SELECT name, number FROM ignored_face JOIN photo ON photo.id = ignored_face.photo '
                'WHERE folder = ? AND step = ? AND version = ?', _folder_key(folder), step, version):
            ignored.setdefault(_from_db(name), set()).add(number)
        return ignored

    def set_ignored(self, faces, step, version, ignored):
        """Remember that the user ignores these faces, or no longer does: all of them, or
        none if it raises StoreError. Each is a Photo and the number of the face."""
        with self._transaction() as db:
            for photo, number in faces:
                values = self._row_of(db, photo), step, version, number
                if ignored:
                    db.execute('INSERT OR IGNORE INTO ignored_face VALUES (?, ?, ?, ?)', values)
                else:
                    db.execute('DELETE FROM ignored_face WHERE photo = ? AND step = ? '
                               'AND version = ? AND number = ?', values)

    def crops(self, folder):
        """{file name: (left, top, width, height)} of the crops that the user accepted."""
        return {_from_db(name): tuple(box) for name, *box in self._query(
            'SELECT name, "left", top, width, height FROM crop '
            'JOIN photo ON photo.id = crop.photo WHERE folder = ?', _folder_key(folder))}

    def set_crop(self, photo, box):
        """Remember that the user accepted this crop, or with None that there is none any
        more. Raises StoreError if it can't be saved, or if the photo was changed."""
        self._set_accepted('crop', photo, box)

    def brighter(self, folder):
        """{file name: its Brighter} of the brighter versions that the user accepted."""
        return {_from_db(name): Brighter(*numbers) for name, *numbers in self._query(
            'SELECT name, stops, dark, light FROM brighter '
            'JOIN photo ON photo.id = brighter.photo WHERE folder = ? AND stops IS NOT NULL',
            _folder_key(folder))}

    def kept_as_they_are(self, folder):
        """The file names of the photos for which the user doesn't want a brighter version."""
        return {_from_db(name) for name, in self._query(
            'SELECT name FROM brighter JOIN photo ON photo.id = brighter.photo '
            'WHERE folder = ? AND stops IS NULL', _folder_key(folder))}

    def set_brighter(self, photo, how):
        """Remember that the user accepted this Brighter, or with None that the photo stays as
        it is. Raises the same as set_crop()."""
        self._set_accepted('brighter', photo, astuple(how) if how else (None,) * 3)

    def _set_accepted(self, table, photo, values):
        try:
            unchanged = photo.is_unchanged()
        except OSError:
            unchanged = False
        if not unchanged:
            raise StoreError(self._changed(photo))
        with self._transaction() as db:
            row = self._row_of(db, photo)
            if values is None:
                db.execute(f'DELETE FROM {table} WHERE photo = ?', (row,))
            else:
                places = ', '.join('?' * (1 + len(values)))
                db.execute(f'INSERT OR REPLACE INTO {table} VALUES ({places})', (row, *values))

    @staticmethod
    def _changed(photo):
        return (f'{photo.name} has changed since Photo Curator looked at it. '
                'Please run this step again')

    def _row_of(self, db, photo):
        """The id of the row of a photo that was measured. Raises StoreError if there is
        another photo by now."""
        def find():
            return db.execute('SELECT id, identity FROM photo WHERE folder = ? AND name = ?',
                              (_folder_key(photo.path.parent), _to_db(photo.name))).fetchone()
        row = find()
        try:
            if not row and photo.is_unchanged():     # the data folder was deleted in the meantime
                self._add(db, photo)
                row = find()
        except OSError:
            pass                                     # the photo is gone too
        if not row or row[1] != photo.identity:
            raise StoreError(self._changed(photo))
        return row[0]

    # -------------------------------------------------------------------- runs
    def start_run(self, settings):
        """Begin the record of a run. Until it ends, its outcome is `running`,
        and stays that if the app is killed."""
        with self._transaction() as db:
            return db.execute('INSERT INTO run (started, outcome, settings) VALUES (?, ?, ?)',
                              (_now(), 'running', json.dumps(settings))).lastrowid

    def end_run(self, run, outcome, message='', decisions=()):
        with self._transaction() as db:
            db.execute('UPDATE run SET ended = ?, outcome = ?, message = ?, decisions = ? '
                       'WHERE id = ?', (_now(), outcome, message, json.dumps(list(decisions)), run))


def _folder_key(folder):
    return _to_db(os.path.realpath(folder))


def delete_measured(prefix):
    """Delete what steps whose name starts with `prefix` measured, if there is saved data at
    all: opening it would create it. Returns how many there were."""
    if not (paths.data_folder() / FILE_NAME).exists():
        return 0
    with open_store() as store:
        return store.delete_measurements(prefix)


def damaged_files():
    """The damaged files that were kept, and can still contain anything."""
    return sorted(paths.data_folder().glob('*-damaged-*.db'))
