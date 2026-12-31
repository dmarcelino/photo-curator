"""The app's own places, and whether a path lies in a folder. Imports nothing from the app.

The places are functions, so that nothing is fixed when a module is imported. Call them
through this module, as in `paths.cache_folder()`: then the tests can redirect them here for
every module at once.
"""

import os
import sys
import tempfile
from pathlib import Path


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
    return Path(tempfile.gettempdir()) / 'photocurator_thumbs'


def prepare_cache_folder():
    """Only the page calls this, when it starts."""
    cache_folder().mkdir(parents=True, exist_ok=True)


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
