#!/usr/bin/env python3
"""Start an offline bundle through its own launcher, check that it works, and
run Cull, Dedup, Rank and an export on a few photos.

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
TESTS = Path(__file__).resolve().parent.parent / 'tests'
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


# Four photos, two of them the same. Run by the bundle's own Python and libraries.
MAKE_PHOTOS = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from helpers import raw_photo, save, scene
folder = Path(sys.argv[2])
save(folder / 'a.jpg', scene(1))
save(folder / 'copy.jpg', scene(1))
save(folder / 'phone.heic', scene(2))
raw_photo(folder / 'camera.rw2')
"""


def bundle_python(folder):
    """The Python that the bundle's launcher uses, and an environment for it."""
    bundled = [folder / 'python' / 'python.exe', folder / 'python' / 'bin' / 'python3']
    # The Mac bundle has no Python inside; its launcher uses Apple's.
    python = next((p for p in bundled if p.exists()), '/usr/bin/python3')
    env = dict(os.environ, PYTHONPATH=str(folder / 'libs'), PYTHONDONTWRITEBYTECODE='1')
    return str(python), env


def make_photos(folder, dest):
    python, env = bundle_python(folder)
    subprocess.run([python, '-c', MAKE_PHOTOS, str(TESTS), str(dest)], env=env, check=True)


def port_open():
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(('127.0.0.1', PORT)) == 0


def start(folder, shim, home, log):
    (launcher,) = [folder / name for name in LAUNCHERS if (folder / name).exists()]
    # A data folder and a home of its own keep the test out of the user's.
    env = dict(os.environ, PHOTOCURATOR_DATA=str(home / 'data'))
    if os.name == 'nt':
        # The .bat needs a real console: `timeout` refuses redirected input.
        return subprocess.Popen(['cmd', '/c', str(launcher)], env=env,
                                creationflags=subprocess.CREATE_NEW_CONSOLE)
    # Stand-ins, so the test doesn't open a browser.
    for name in ('open', 'xdg-open'):
        (shim / name).write_text('#!/bin/sh\n')
        (shim / name).chmod(0o755)
    env.update(PATH=f'{shim}{os.pathsep}{os.environ["PATH"]}', HOME=str(home))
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


def get(path, data=None):
    request = urllib.request.Request(URL + path)
    if data is not None:
        request.data = json.dumps(data).encode()
        request.add_header('Content-Type', 'application/json')
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def snapshot(folder):
    """Everything in the folder, hidden files included, and the folder itself."""
    return {str(p.relative_to(folder)): (p.stat().st_mtime_ns, p.stat().st_mode,
                                         p.read_bytes() if p.is_file() else None)
            for p in [folder, *folder.rglob('*')]}


def run_step(step, folder):
    get(f'/api/run/{step}', {'folder': str(folder)})
    return wait_for(step)


def wait_for(step):
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        time.sleep(0.5)
        progress = json.loads(get(f'/api/progress/{step}'))
        if not progress['running'] and progress['status'] != 'Idle':
            assert progress['status'].startswith('Done'), f'{step}: {progress["status"]}'
            return progress
    sys.exit(f'{step} did not finish: {progress["status"]}')


def command_line(folder, home, *args):
    """The JSON of a command, run by the bundle's own Python with data of its own."""
    python, env = bundle_python(folder)
    env.update(HOME=str(home), PHOTOCURATOR_DATA=str(home / 'command line data'))
    result = subprocess.run([python, '-m', 'curator', *map(str, args), '--json'], env=env,
                            cwd=folder / 'app', stdout=subprocess.PIPE, timeout=TIMEOUT)
    assert result.returncode == 0, f'curator {args[0]} ended with {result.returncode}'
    return json.loads(result.stdout)


def check(folder, home, photos, output):
    assert b'<title>Photo Curator v' in get('/'), 'unexpected start page'
    support = json.loads(get('/api/shortcuts'))
    assert support['rawpy'], 'RAW support is off'
    assert support['heif'], 'HEIC support is off'

    before = snapshot(photos)
    names = sorted(p.name for p in photos.iterdir())
    culled = sorted(p['name'] for p in run_step('cull', photos)['photos'])
    assert culled == names, f'Cull read {culled}, not {names}'
    groups = run_step('dedup', photos)['stats']['groups']
    assert groups == 3, f'Dedup kept {groups} photos, not 3'
    ranked = [p['name'] for p in run_step('rank', photos)['photos']]
    assert len(ranked) == 3, f'Rank scored {ranked}, not 3 photos'
    assert {'phone.heic', 'camera.rw2'} < set(ranked), f'Rank scored only {ranked}'

    get('/api/export', {'profile': 'whatsapp-hd', 'output': str(output), 'topn': 3})
    result = wait_for('export')['result']
    assert result['exported'] == 3 and not result['failed'], f'Export: {result}'
    exported = sorted(Path(result['folder']).iterdir())
    expected = [f'{rank:03d}_{Path(name).stem}.jpg' for rank, name in enumerate(ranked, 1)]
    assert [p.name for p in exported] == expected, f'Exported {exported}, not {expected}'
    for path in exported:
        data = path.read_bytes()
        assert data.startswith(b'\xff\xd8') and data.endswith(b'\xff\xd9'), f'{path} is no JPEG'
        assert b'Exif' not in data and b'Panasonic' not in data, f'{path} has metadata'

    checks = command_line(folder, home, 'doctor')['checks']
    assert all(c['result'] == 'ok' for c in checks), f'doctor: {checks}'
    document = command_line(folder, home, 'run', photos, '--output', output)
    chosen = sorted((p for p in document['photos'] if p['rank']), key=lambda p: p['rank'])
    assert [p['name'] for p in chosen] == ranked, f'The command line chose {chosen}, not {ranked}'
    again = sorted(Path(document['export']['folder']).iterdir())
    # Not their bytes: the colour profile in a JPEG has the time the app started.
    assert [(p.name, p.stat().st_size) for p in again] == [
        (p.name, p.stat().st_size) for p in exported], (
        'The command line exported something else than the page')

    after = snapshot(photos)
    changed = sorted(p for p in {*before, *after} if before.get(p) != after.get(p))
    assert not changed, f'The photo folder changed: {changed}'


def main():
    target = Path(sys.argv[1]).resolve()
    if port_open():
        sys.exit(f'Port {PORT} is already in use')
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        for name in ('bundle', 'shim', 'home', 'photos', 'exports'):
            (tmp / name).mkdir()
        folder = target if target.is_dir() else unpack(target, tmp / 'bundle')
        make_photos(folder, tmp / 'photos')
        with (tmp / 'launcher.log').open('w+b') as log:
            process = start(folder, tmp / 'shim', tmp / 'home', log)
            try:
                deadline = time.monotonic() + TIMEOUT
                while not port_open():
                    if process.poll() is not None or time.monotonic() > deadline:
                        log.seek(0)
                        sys.exit('The app did not start:\n'
                                 + log.read().decode('utf-8', 'replace'))
                    time.sleep(1)
                check(folder, tmp / 'home', tmp / 'photos', tmp / 'exports')
            finally:
                stop(process)
    print(f'OK: {target.name} starts, and culls, dedups, ranks and exports JPEG, HEIC and RAW, '
          'on the page and on the command line')


if __name__ == '__main__':
    main()
