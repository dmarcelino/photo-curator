#!/usr/bin/env python3
"""Start an offline bundle through its own launcher and check that it works.

    python packaging/smoke_test.py <archive or unpacked folder>

Run it on the OS the bundle is for, with port 5014 free.
"""

import json
import os
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

PORT = 5014
URL = f'http://127.0.0.1:{PORT}'
TIMEOUT = 180
LAUNCHERS = ('Start Photo Curator.command', 'Start Photo Curator.bat',
             'start-photo-curator.sh')


def unpack(archive, dest):
    if archive.name.endswith('.tar.gz'):
        subprocess.run(['tar', '-xzf', str(archive), '-C', str(dest)], check=True)
    elif os.name == 'nt':
        with zipfile.ZipFile(archive) as z:
            z.extractall(dest)
    else:  # zipfile would drop the launcher's executable bit
        subprocess.run(['unzip', '-q', str(archive), '-d', str(dest)], check=True)
    (folder,) = dest.iterdir()
    return folder


def port_open():
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(('127.0.0.1', PORT)) == 0


def start(folder, shim, log):
    (launcher,) = [folder / name for name in LAUNCHERS if (folder / name).exists()]
    if os.name == 'nt':
        # The .bat needs a real console: `timeout` refuses redirected input.
        return subprocess.Popen(['cmd', '/c', str(launcher)],
                                creationflags=subprocess.CREATE_NEW_CONSOLE)
    # Stand-ins, so the test doesn't open a browser.
    for name in ('open', 'xdg-open'):
        (shim / name).write_text('#!/bin/sh\n')
        (shim / name).chmod(0o755)
    env = dict(os.environ, PATH=f'{shim}{os.pathsep}{os.environ["PATH"]}')
    env.setdefault('TERM', 'xterm')
    return subprocess.Popen([str(launcher)], env=env, stdin=subprocess.DEVNULL,
                            stdout=log, stderr=log, start_new_session=True)


def stop(process):
    if os.name == 'nt':
        subprocess.run(['taskkill', '/T', '/F', '/PID', str(process.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    process.wait(timeout=30)


def get(path):
    with urllib.request.urlopen(URL + path, timeout=30) as response:
        return response.read()


def check():
    assert b'<title>Photo Curator v' in get('/'), 'unexpected start page'
    for name in ('maplibre-gl-csp.js', 'maplibre-gl-csp-worker.js', 'maplibre-gl.css'):
        assert get(f'/vendor/{name}'), f'{name} is empty'
    support = json.loads(get('/api/shortcuts'))
    assert support['rawpy'], 'RAW support is off'
    assert support['heif'], 'HEIC support is off'


def main():
    target = Path(sys.argv[1]).resolve()
    if port_open():
        sys.exit(f'Port {PORT} is already in use')
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        for name in ('bundle', 'shim'):
            (tmp / name).mkdir()
        folder = target if target.is_dir() else unpack(target, tmp / 'bundle')
        with (tmp / 'launcher.log').open('w+b') as log:
            process = start(folder, tmp / 'shim', log)
            try:
                deadline = time.monotonic() + TIMEOUT
                while not port_open():
                    if process.poll() is not None or time.monotonic() > deadline:
                        log.seek(0)
                        sys.exit('The app did not start:\n'
                                 + log.read().decode('utf-8', 'replace'))
                    time.sleep(1)
                check()
            finally:
                stop(process)
    print(f'OK: {target.name} starts, with map files, RAW and HEIC support')


if __name__ == '__main__':
    main()
