"""The model files of optional features: loading, installing, checking and removing them.

Small ones are part of the app, in the folder `included`, and nothing here ever changes
that folder. The others are installed in the data folder, if the user asks for it. An entry
says what its files are for, in `name`. Both kinds are checked each time they are used.

Only install() contacts another computer. The command `models install …` and the button on
the page call it, and nothing else does.
"""

import hashlib
import http.client
import os
import queue
import re
import ssl
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from . import paths

# OpenCV's collection of models, always as it was at this commit.
OPENCV_ZOO = ('https://media.githubusercontent.com/media/opencv/opencv_zoo/'
              'eb9f4f2d4b79b58e5513b5d25d5f0243a8357bf4/models/')
INCLUDED = Path(__file__).resolve().parent / 'included'
_TIMEOUT = 30      # seconds without any data
_PART = 256 * 1024                       # bytes, between two reports of the progress
_LOOK = 0.2        # seconds until the next one if nothing arrives
# Where Linux distributions like Red Hat's have the certificates of the system.
_OTHER_CERTIFICATES = Path('/etc/pki/tls/certs/ca-bundle.crt')
_using_files = threading.Lock()          # Windows can't replace a file that is being read


class ModelError(Exception):
    """Models can't be used or installed. The message is meant for the user."""


class IncludedError(ModelError):
    """The same for a file that is part of the app, so installing can't help."""


@dataclass(frozen=True)
class ModelFile:
    name: str
    title: str                           # for people
    url: str                             # where it is published
    size: int
    sha256: str
    licence: str
    included: bool = False               # whether it is part of the app

    @property
    def host(self):
        return urlsplit(self.url).hostname


def models_folder():
    return paths.data_folder() / 'models'


# --------------------------------------------------------------------------- #
#  Checking
# --------------------------------------------------------------------------- #
def _is_expected(content, file):
    return len(content) == file.size and hashlib.sha256(content).hexdigest() == file.sha256


def _read_included(file):
    try:
        content = (INCLUDED / file.name).read_bytes()
    except OSError:
        content = b''
    if not _is_expected(content, file):
        raise IncludedError(f'{file.name} is part of Photo Curator, but is missing or damaged. '
                            'Download Photo Curator again')
    return content


def _read_installed(file):
    """The content of a model file, or None if it is missing. Raises ModelError if
    it isn't exactly the expected one."""
    path = models_folder() / file.name
    try:
        with _using_files:
            content = path.read_bytes()
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as error:
        raise ModelError(f"{path} can't be read: {error.strerror}") from error
    if not _is_expected(content, file):
        raise ModelError(f'{path} is incomplete or was changed')
    return content


def _to_install(entry):
    return [file for file in entry.files if not file.included]


def _contents(entry):
    """{name: content} of the files, or None if none of those to install is there."""
    # First, because installing doesn't help if one of these is damaged.
    contents = {file.name: _read_included(file) for file in entry.files if file.included}
    installed = {file.name: _read_installed(file) for file in _to_install(entry)}
    missing = [name for name, content in installed.items() if content is None]
    if missing and len(missing) == len(installed):
        return None
    if missing:
        raise ModelError(f'{models_folder() / missing[0]} is missing')
    return {**contents, **installed}


def is_installed(entry):
    """Whether it can be used. Raises ModelError if files are damaged or some are missing,
    and IncludedError if that is a file of the app."""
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
def install(entry, source=None, say=print, progress=lambda done, total: None):
    """Install the files that are missing or damaged, from the folder `source` or
    else from where they are published.

    A file gets its real name only once it is complete and the expected one. During a
    download, `progress` often gets how many bytes are there, and of how many. It can raise
    an exception to stop."""
    folder, files = models_folder(), missing(entry)
    total, done = sum(file.size for file in files), 0
    try:
        folder.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        folder.mkdir(mode=0o700, exist_ok=True)
        for file in files:
            if source is None:
                say(f'Downloading {file.name} ({megabytes(file.size)}) …')
                content = _download(file, lambda count, before=done: progress(
                    before + count, total))
            else:
                say(f'Copying {file.name} …')
                content = _copy(Path(source) / file.name, file)
            if not _is_expected(content, file):
                raise ModelError(f'{file.name} is not the expected file, so it was not '
                                 'installed')
            _save(content, file)
            done += file.size
    except OSError as error:
        raise ModelError(f"Can't write to {folder}: {error.strerror or error}") from error


def missing(entry):
    """The files that have to be installed, because they are missing or damaged."""
    def is_fine(file):
        try:
            return _read_installed(file) is not None
        except ModelError:
            return False
    return [file for file in _to_install(entry) if not is_fine(file)]


def _part(file):
    return models_folder() / f'{file.name}.part'


def _save(content, file):
    part = _part(file)
    try:
        part.write_bytes(content)
        with _using_files:
            os.replace(part, models_folder() / file.name)
    finally:
        if part.exists():
            part.unlink()


def _trusted():
    """The certificates to check a server with: those of the system. The Python in the Linux
    package was built elsewhere, so it can look for them in places that have none here.

    Since Python 3.13, a certificate also has to follow rules that those of some company networks
    break. That isn't needed here: who signed it and the name of the server are still checked, and
    so is the content of each file."""
    context = ssl.create_default_context()
    context.verify_flags &= ~ssl.VERIFY_X509_STRICT
    own = ssl.get_default_verify_paths()
    if (not own.cafile and not _has_certificates(own.capath)
            and _OTHER_CERTIFICATES.is_file()):
        context.load_verify_locations(_OTHER_CERTIFICATES)
    return context


def _has_certificates(folder):
    """Whether OpenSSL finds any in this folder. It only looks for files that are named after
    what they contain, and the folder can have others."""
    try:
        return any(re.fullmatch(r'[0-9a-f]{8}\.\d+', name) for name in os.listdir(folder or ''))
    except OSError:
        return False


def _download(file, progress):
    """What is at the address of the file: at most one byte more than expected, which shows
    that it is too long."""
    # Another thread waits for the server, so that `progress` can stop this one meanwhile.
    news, given_up = queue.Queue(), threading.Event()
    threading.Thread(target=_fetch, args=(file, news, given_up), daemon=True).start()
    content, part = bytearray(), b''
    try:
        while part is not None:
            try:
                part = news.get(timeout=_LOOK)
            except queue.Empty:
                part = b''
            if isinstance(part, bytes):
                content += part
            progress(min(len(content), file.size))
            if isinstance(part, (OSError, http.client.HTTPException)):
                raise ModelError(f'{file.name} could not be downloaded: '
                                 f'{getattr(part, "reason", None) or part}') from part
            if isinstance(part, BaseException):
                raise part
    finally:
        given_up.set()
    return bytes(content)


def _fetch(file, news, given_up):
    """Put the parts of the file into the queue `news`, and then None or an exception."""
    try:
        # Says nothing but the address and the version of Python.
        with urllib.request.urlopen(file.url, timeout=_TIMEOUT, context=_trusted()) as response:
            size = 0
            while size <= file.size and not given_up.is_set():
                part = response.read(min(_PART, file.size + 1 - size))
                if not part:
                    break
                size += len(part)
                news.put(part)
            if size < file.size and response.length:
                raise ConnectionError('the connection was lost')
        news.put(None)
    except BaseException as error:           # or the other thread would wait forever
        news.put(error)


def _copy(path, file):
    try:
        with open(path, 'rb') as source:
            return source.read(file.size + 1)
    except FileNotFoundError as error:
        raise ModelError(f'{path} does not exist') from error
    except OSError as error:
        raise ModelError(f"{path} can't be read: {error.strerror}") from error


def megabytes(size):
    return f'{size / 1e6:.1f} MB'


# --------------------------------------------------------------------------- #
#  Removing
# --------------------------------------------------------------------------- #
def remove(entry):
    """Delete the installed model files, also those that an earlier version installed and
    that are part of the app now. Returns False if there were none."""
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
