"""The app's own places, and whether a path lies in a folder. Imports nothing from the app."""

import os
import sys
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
