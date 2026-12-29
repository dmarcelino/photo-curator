"""The model files of optional features: installing, checking and removing them.

They are not part of the app. An entry says what they are for, in `name`, and which
command installs them, in `install`. Only install() contacts another computer, and only
the commands `models install …` call it.
"""

import hashlib
import http.client
import os
import shutil
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .store import data_folder

# OpenCV's collection of models, always as it was at this commit.
OPENCV_ZOO = ('https://media.githubusercontent.com/media/opencv/opencv_zoo/'
              'eb9f4f2d4b79b58e5513b5d25d5f0243a8357bf4/models/')
_TIMEOUT = 30      # seconds without any data


class ModelError(Exception):
    """Models can't be used or installed. The message is meant for the user."""


@dataclass(frozen=True)
class ModelFile:
    name: str
    title: str                           # for people
    url: str
    size: int
    sha256: str
    licence: str


def models_folder():
    return data_folder() / 'models'


# --------------------------------------------------------------------------- #
#  Checking
# --------------------------------------------------------------------------- #
def _is_expected(content, file):
    return len(content) == file.size and hashlib.sha256(content).hexdigest() == file.sha256


def _read(file):
    """The content of a model file, or None if it is missing. Raises ModelError if
    it isn't exactly the expected one."""
    path = models_folder() / file.name
    try:
        content = path.read_bytes()
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as error:
        raise ModelError(f"{path} can't be read: {error.strerror}") from error
    if not _is_expected(content, file):
        raise ModelError(f'{path} is incomplete or was changed')
    return content


def _contents(entry):
    """{name: content} of the installed files, or None if there are none."""
    contents = {file.name: _read(file) for file in entry.files}
    missing = [name for name, content in contents.items() if content is None]
    if len(missing) == len(contents):
        return None
    if missing:
        raise ModelError(f'{models_folder() / missing[0]} is missing')
    return contents


def is_installed(entry):
    """Raises ModelError if the files are damaged or some are missing."""
    return _contents(entry) is not None


def load(entry):
    """The loaded model. Raises ModelError if it isn't installed or is damaged."""
    contents = _contents(entry)
    if contents is None:
        raise ModelError(f'{entry.name} is not installed')
    return entry.load(contents)


# --------------------------------------------------------------------------- #
#  Installing
# --------------------------------------------------------------------------- #
def install(entry, source=None, say=print):
    """Install the files that are missing or damaged, from the folder `source` or
    else from where they are published.

    A file gets its real name only once it is complete and the expected one."""
    folder = models_folder()
    try:
        folder.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        folder.mkdir(mode=0o700, exist_ok=True)
        for file in missing(entry):
            part = _part(file)
            try:
                if source is None:
                    say(f'Downloading {file.name} ({megabytes(file.size)}) …')
                    _download(file, part)
                else:
                    say(f'Copying {file.name} …')
                    _copy(Path(source) / file.name, part)
                if not _is_expected(part.read_bytes(), file):
                    raise ModelError(f'{file.name} is not the expected file, so it was not '
                                     'installed')
                os.replace(part, folder / file.name)
            finally:
                if part.exists():
                    part.unlink()
    except OSError as error:
        raise ModelError(f"Can't write to {folder}: {error.strerror or error}") from error


def missing(entry):
    """The files that have to be installed, because they are missing or damaged."""
    def is_fine(file):
        try:
            return _read(file) is not None
        except ModelError:
            return False
    return [file for file in entry.files if not is_fine(file)]


def _part(file):
    return models_folder() / f'{file.name}.part'


def _download(file, part):
    try:
        # Says nothing but the address and the version of Python.
        with urllib.request.urlopen(file.url, timeout=_TIMEOUT) as response:
            content = response.read(file.size + 1)       # one more shows that it is too long
            cut_off = len(content) < file.size and response.length
    except (OSError, http.client.HTTPException) as error:
        raise ModelError(f'{file.name} could not be downloaded: '
                         f'{getattr(error, "reason", None) or error}') from error
    if cut_off:
        raise ModelError(f'{file.name} could not be downloaded: the connection was lost')
    part.write_bytes(content)


def _copy(path, part):
    try:
        shutil.copyfile(path, part)
    except FileNotFoundError as error:
        raise ModelError(f'{path} does not exist') from error


def megabytes(size):
    return f'{size / 1e6:.1f} MB'


# --------------------------------------------------------------------------- #
#  Removing
# --------------------------------------------------------------------------- #
def remove(entry):
    """Delete the model files. Returns False if there were none."""
    paths = [p for file in entry.files for p in (models_folder() / file.name, _part(file))
             if p.exists()]
    try:
        for path in paths:
            path.unlink()
        if paths and not any(models_folder().iterdir()):
            models_folder().rmdir()
    except OSError as error:
        raise ModelError(f"Can't delete the model files in {models_folder()}: "
                         f'{error.strerror}') from error
    return bool(paths)
