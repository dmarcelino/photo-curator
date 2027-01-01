"""The parts of the app that stand on their own: the command line must not need the page, and the
page needs Flask only for its routes. And the file that starts it."""

import http.client
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from helpers import wait_until

ROOT = Path(__file__).resolve().parent.parent
MODULES = sorted(p.stem for p in (ROOT / 'curator').glob('*.py') if not p.stem.startswith('__'))


@pytest.mark.parametrize('module', ['', *MODULES])
def test_no_module_needs_flask_or_the_page(module):
    name = f'curator.{module}'.rstrip('.')
    code = (f'import sys, {name}\n'
            'print(sorted({"flask", "photo_curator", "web"} & set(sys.modules)))')
    result = subprocess.run([sys.executable, '-c', code], cwd=ROOT, check=True,
                            capture_output=True, text=True)
    assert result.stdout.strip() == '[]'


def test_only_the_routes_need_flask():
    """Everything else of the page can be used and tested without a request."""
    code = ('import sys\n'
            'from web import pictures, session, steps, system\n'
            'print(sorted({"flask", "werkzeug", "photo_curator", "web.app"} & set(sys.modules)))')
    result = subprocess.run([sys.executable, '-c', code], cwd=ROOT, check=True,
                            capture_output=True, text=True)
    assert result.stdout.strip() == '[]'


def test_the_start_file_starts_the_app(tmp_path):
    """As the launchers do. No other test uses this file, because the page's Python is in web/."""
    for name in 'home', 'temp':
        (tmp_path / name).mkdir()
    with socket.socket() as free:
        free.bind(('127.0.0.1', 0))
        port = free.getsockname()[1]
    places = dict.fromkeys(('HOME', 'USERPROFILE'), str(tmp_path / 'home'))
    places.update(dict.fromkeys(('TMPDIR', 'TEMP', 'TMP'), str(tmp_path / 'temp')),
                  PHOTOCURATOR_DATA=str(tmp_path / 'data'), PHOTOCURATOR_PORT=str(port))
    log = tmp_path / 'log.txt'

    def page():
        connection = http.client.HTTPConnection('127.0.0.1', port, timeout=30)
        try:
            connection.request('GET', '/')
            return connection.getresponse().read().decode('utf-8')
        except OSError:                      # not yet
            return ''
        finally:
            connection.close()
    with log.open('wb') as out, subprocess.Popen(
            [sys.executable, 'photo_curator.py'], cwd=ROOT, env={**os.environ, **places},
            stdout=out, stderr=subprocess.STDOUT) as process:
        try:
            wait_until(lambda: process.poll() is not None or page())
            assert process.poll() is None, log.read_text('utf-8')
            assert '<title>' in page()
            # The folder for the cache is made before the first request.
            assert any((tmp_path / 'temp').iterdir())
        finally:
            process.terminate()
