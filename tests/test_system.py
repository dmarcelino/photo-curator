"""What the page asks of the computer: where camera cards are, and the folder dialog. With a fake
disk and fake programs, so that no test opens a dialog or looks at the real cards. How Windows lists
its drives is in test_access_guard.py."""

import logging
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from helpers import save, scene

from web import system


# ------------------------------------------------------------------- camera cards

@pytest.fixture
def disk(tmp_path, monkeypatch):
    """Makes a folder on a computer with macOS or Linux, whose `/` is a folder of the test. The user
    is set with `disk.user(…)`."""
    environ = {}
    monkeypatch.setattr(system, 'os', SimpleNamespace(name='posix', environ=environ))
    monkeypatch.setattr(system, 'Path', lambda path: tmp_path / str(path).lstrip('/'))

    def folder(path):
        (tmp_path / path.lstrip('/')).mkdir(parents=True)
    folder.user = lambda **names: environ.update(names)
    return folder


def roots(tmp_path):
    return ['/' + root.relative_to(tmp_path).as_posix() for root in system._sd_roots()]


def test_where_cards_are_on_a_mac(disk, tmp_path):
    disk.user(USER='someone')
    for name in 'NIKON', 'Macintosh HD', '.hidden':
        disk(f'/Volumes/{name}')
    (tmp_path / 'Volumes' / 'a file').write_text('')
    assert roots(tmp_path) == ['/Volumes/Macintosh HD', '/Volumes/NIKON']


@pytest.mark.parametrize('names', [{'USER': 'someone'}, {'LOGNAME': 'someone'},
                                   {'USER': '', 'LOGNAME': 'someone'}])
def test_where_cards_are_on_linux(disk, tmp_path, names):
    """First those of the user, and each once."""
    disk.user(**names)
    for place in '/mnt/disk', '/media/cdrom', '/media/someone/B', '/media/someone/A':
        disk(place)
    disk('/run/media/someone/C')
    disk('/run/media/another/D')
    assert roots(tmp_path) == ['/media/someone/A', '/media/someone/B', '/run/media/someone/C',
                               '/media/cdrom', '/media/someone', '/mnt/disk']


def test_where_cards_are_if_the_user_has_no_name(disk, tmp_path):
    disk('/media/someone/A')
    disk('/run/media/someone/C')
    assert roots(tmp_path) == ['/media/someone']


def test_a_place_that_cannot_be_listed_is_passed_over(disk, tmp_path, monkeypatch):
    disk('/Volumes/CARD')
    disk('/mnt/disk')
    look = Path.iterdir

    def refuse(folder):
        if folder.name == 'Volumes':
            raise PermissionError(13, 'Permission denied')
        return look(folder)
    monkeypatch.setattr(Path, 'iterdir', refuse)
    assert roots(tmp_path) == ['/mnt/disk']


def test_the_cards_that_are_in_the_computer(tmp_path, monkeypatch):
    save(tmp_path / 'CARD' / 'DCIM' / '100NIKON' / 'a.jpg', scene(1, (80, 60)))
    (tmp_path / 'USB').mkdir()
    monkeypatch.setattr(system, '_sd_roots', lambda: [tmp_path / 'USB', tmp_path / 'CARD'])
    assert system.detect_sd_cards() == [
        {'path': str(tmp_path / 'CARD' / 'DCIM' / '100NIKON'), 'brand': 'Nikon'}]


# -------------------------------------------------------------- the folder dialog

@pytest.fixture
def dialog(monkeypatch):
    """Answers in place of the system's dialog. Returns what was started: (the command, the
    options)."""
    def on(name, answer):
        started = []

        def run(command, **options):
            started.append((command, options))
            if isinstance(answer, Exception):
                raise answer
            return SimpleNamespace(stdout=answer)
        monkeypatch.setattr(system, 'os', SimpleNamespace(name=name))
        monkeypatch.setattr(subprocess, 'run', run)
        return started
    return on


@pytest.mark.parametrize('allow_new', [False, True])
def test_the_dialog_of_a_mac(dialog, allow_new):
    started = dialog('posix', '/Users/someone/My photos/\n')
    assert system.native_folder_dialog('Pick one', allow_new) == '/Users/someone/My photos'
    ((command, options),) = started
    assert command == ['osascript', '-e',
                       'POSIX path of (choose folder with prompt "Pick one")']
    assert options == {'capture_output': True, 'text': True, 'timeout': 120}


@pytest.mark.parametrize('allow_new, button', [(False, '$false'), (True, '$true')])
def test_the_dialog_of_windows(dialog, allow_new, button):
    started = dialog('nt', 'E:\\\r\n')
    assert system.native_folder_dialog('Pick one', allow_new) == 'E:\\'      # not `E:`
    ((command, options),) = started
    assert command[:-1] == ['powershell', '-NoProfile', '-STA', '-Command']
    assert "$d.Description = 'Pick one';" in command[-1]
    assert f'$d.ShowNewFolderButton = {button};' in command[-1]
    # Names with accents arrive as they are, also if the console uses another code page.
    assert command[-1].startswith('[Console]::OutputEncoding = [Text.Encoding]::UTF8;')
    assert (options['encoding'], options['timeout']) == ('utf-8-sig', 300)


@pytest.mark.parametrize('name', ['posix', 'nt'])
def test_a_cancelled_dialog(dialog, name):
    dialog(name, '\n')
    assert system.native_folder_dialog() is None


@pytest.mark.parametrize('name', ['posix', 'nt'])
@pytest.mark.parametrize('error', [FileNotFoundError('no such program'),
                                   subprocess.TimeoutExpired('dialog', 120)])
def test_a_dialog_that_cannot_be_shown(dialog, caplog, name, error):
    dialog(name, error)
    with caplog.at_level(logging.WARNING):
        assert system.native_folder_dialog() is None
    assert 'folder dialog fail' in caplog.text
