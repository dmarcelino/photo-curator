"""The app's own places, and whether a path lies in a folder. Imports nothing from the app.

The places are functions, so that nothing is fixed when a module is imported. Call them
through this module, as in `paths.cache_folder()`: then the tests can redirect them here for
every module at once.
"""

import atexit
import logging
import os
import shutil
import signal
import stat
import sys
import tempfile
import uuid
from pathlib import Path

logger = logging.getLogger(__name__)

# The cache folder of this run, if the usual one can't be used.
_instead = None

# The launchers send the first one, and closing the window of a terminal the second one, which
# Windows doesn't have.
_ENDING = [getattr(signal, name) for name in ('SIGTERM', 'SIGHUP') if hasattr(signal, name)]


def default_data_folder(system=sys.platform, env=os.environ, home=None):
    home = Path(home or Path.home())
    if system == 'darwin':
        return home / 'Library' / 'Application Support' / 'Photo Curator'
    if system == 'win32':
        return Path(env.get('LOCALAPPDATA') or home / 'AppData' / 'Local') / 'Photo Curator'
    base = env.get('XDG_DATA_HOME', '')      # to be ignored if it is relative
    return Path(base if os.path.isabs(base) else home / '.local' / 'share') / 'photo-curator'


def data_folder():
    chosen = os.environ.get('PHOTOCURATOR_DATA')
    if chosen:
        return Path(os.path.abspath(os.path.expanduser(chosen)))
    return default_data_folder()


def cache_folder():
    """For thumbnails and previews, which are quick to make again."""
    return _instead or Path(tempfile.gettempdir()) / 'photocurator_thumbs'


def prepare_cache_folder():
    """Create the cache folder, and let only the user open it, also if it exists already. If that
    isn't possible, cache_folder() is a new one from now on, which is removed when the app ends.
    Only the page calls this, when it starts."""
    global _instead
    folder = cache_folder()
    if not hasattr(os, 'getuid'):
        # Windows: the folder is in the user's profile, which other users can't open, and
        # chmod() can do little.
        folder.mkdir(parents=True, exist_ok=True)
        return
    try:
        _make_private(folder)
    except OSError as e:
        _instead = Path(tempfile.mkdtemp(prefix=f'{folder.name}_'))      # is private
        _remove_at_the_end(_instead)
        logger.warning(f"{folder} can't be used for thumbnails: {e.strerror or e}. Until Photo "
                       f'Curator ends, they are in {_instead}')


def restore_cache_folder():
    """Create the cache folder again if it is gone while the page runs, for example because the
    system cleaned its temporary folder, as private as prepare_cache_folder() made it. Returns
    whether it can be used. A folder that is only for this run doesn't come back: it is gone
    because the app ends, and a new one would stay."""
    folder = cache_folder()
    if _instead:
        return folder.is_dir()
    try:
        if hasattr(os, 'getuid'):
            _make_private(folder)
        else:                                # Windows: as in prepare_cache_folder()
            folder.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        logger.warning(f"{folder} is gone and can't be used for thumbnails again: "
                       f'{e.strerror or e}')
        return False
    return True


def _make_private(folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    check_own(folder)                        # chmod() would follow a link
    os.chmod(folder, 0o700)                  # mkdir() leaves an existing one as it is


def check_own(folder):
    """Raise an OSError if this is not a real folder, or, on a system with user ids, not one of
    this user. Anyone can put a folder or a link into a shared temporary folder."""
    info = os.lstat(folder)                  # doesn't follow a link
    if stat.S_ISLNK(info.st_mode):
        raise OSError('it is a link')
    if not stat.S_ISDIR(info.st_mode):
        raise OSError('it is not a folder')
    if hasattr(os, 'getuid') and info.st_uid != os.getuid():
        raise OSError('it belongs to another user')


def _remove_at_the_end(folder):
    """Remove a folder that was just made, with all that is in it by then."""
    made = os.lstat(folder)
    away = folder.with_name(f'{folder.name}_{uuid.uuid4().hex}')

    def is_here(place):                      # and not what someone else gave this name since
        try:
            return os.path.samestat(made, os.lstat(place))
        except OSError:                      # missing
            return False

    def remove():
        _ignore(signal.SIGINT, *_ENDING)     # they would end this in the middle
        if not is_here(folder):
            return
        # Threads that answer requests can still write. Under another name, they don't find it.
        try:
            os.rename(folder, away)
            place = away
        except OSError:
            place = folder
        if is_here(place):
            shutil.rmtree(place, ignore_errors=True)
        if is_here(place):
            logger.warning(f"{place} couldn't be deleted. It can have thumbnails of photos and "
                           'faces in it: delete it yourself')
    atexit.register(remove)
    # Without this, a program that gets one of these signals ends at once.
    for number in _ENDING:
        if signal.getsignal(number) == signal.SIG_DFL:       # and not ignored, as with nohup
            signal.signal(number, _end)


def _end(*_):
    _ignore(*_ENDING)                        # the launcher for Linux sends two
    sys.exit()


def _ignore(*numbers):
    for number in numbers:
        signal.signal(number, signal.SIG_IGN)


def face_folder():
    """For thumbnails of faces: on their own, so that they can be deleted."""
    return cache_folder() / 'faces'


def recents_file():
    """The list of recent folders on the page."""
    return Path.home() / '.photo_curator_recents.json'


def is_inside(path, folder):
    """True if `path` is `folder` or lies in it. Asks the system whether two
    folders are the same one, so links and other spellings of a path (`photos`
    for `Photos` on macOS and Windows) count too. `path` need not exist."""
    current = os.path.realpath(path)
    while True:
        try:
            if os.path.samefile(current, folder):
                return True
        except OSError:       # missing
            pass
        parent = os.path.dirname(current)
        if parent == current:
            return False
        current = parent
