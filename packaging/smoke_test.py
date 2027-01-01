#!/usr/bin/env python3
"""Start an offline bundle through its own launcher, check that it works, and
run Cull, Dedup, Rank, the search for crops and brighter versions and an export on a few
photos.

    python packaging/smoke_test.py <archive or unpacked folder> [--install-people]

Run it on the OS the bundle is for, with port 5018 free. It needs no network, and
the app gets none. With --install-people, it also installs what People needs, like
the button on the page does, and runs People. That downloads 39 MB.
"""

import argparse
import json
import os
import re
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

PORT = 5018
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


# Five photos, two of them the same, and one with a drawn face that is far away. Run by the
# bundle's own Python and libraries.
MAKE_PHOTOS = """
import sys
from pathlib import Path
sys.path[:0] = [sys.argv[1], sys.argv[3]]
from fake_faces import drawn_face
from helpers import raw_photo, save, scene
folder = Path(sys.argv[2])
save(folder / 'a.jpg', scene(1))
save(folder / 'copy.jpg', scene(1))
save(folder / 'phone.heic', scene(2))
raw_photo(folder / 'camera.rw2')
distant = scene(3, (1600, 1200))
distant.paste(drawn_face(90), (700, 400))
save(folder / 'distant.jpg', distant)
"""

# Nothing listens on this port, so a request to another computer fails at once.
NO_NETWORK = {name: 'http://127.0.0.1:9' for name in (
    'http_proxy', 'https_proxy', 'HTTP_PROXY', 'HTTPS_PROXY')}


def bundle_python(folder):
    """The Python that the bundle's launcher uses, and an environment for it."""
    bundled = [folder / 'python' / 'python.exe', folder / 'python' / 'bin' / 'python3']
    # The Mac bundle has no Python inside; its launcher uses Apple's.
    python = next((p for p in bundled if p.exists()), '/usr/bin/python3')
    env = dict(os.environ, PYTHONPATH=str(folder / 'libs'), PYTHONDONTWRITEBYTECODE='1')
    return str(python), env


def make_photos(folder, dest):
    python, env = bundle_python(folder)
    subprocess.run([python, '-c', MAKE_PHOTOS, str(TESTS), str(dest), str(folder / 'app')],
                   env=env, check=True)


def port_open():
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(('127.0.0.1', PORT)) == 0


def start(folder, shim, home, log, network):
    (launcher,) = [folder / name for name in LAUNCHERS if (folder / name).exists()]
    # A data folder and a home of its own keep the test out of the user's.
    env = dict(os.environ, PHOTOCURATOR_DATA=str(home / 'data'), **({} if network else NO_NETWORK))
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


def run_step(step, folder, **options):
    get(f'/api/run/{step}', {'folder': str(folder), **options})
    progress = wait_for(step)
    assert progress['outcome'] == 'finished', f'{step}: {progress}'
    return progress


def wait_for(step):
    deadline = time.monotonic() + TIMEOUT
    while time.monotonic() < deadline:
        time.sleep(0.5)
        progress = json.loads(get(f'/api/progress/{step}'))
        if not progress['running']:
            return progress
    sys.exit(f'{step} did not finish: {progress["status"]}')


def command_line(folder, home, *args):
    """The JSON of a command, run by the bundle's own Python with data of its own."""
    python, env = bundle_python(folder)
    env.update(NO_NETWORK, HOME=str(home), PHOTOCURATOR_DATA=str(home / 'command line data'))
    result = subprocess.run([python, '-m', 'curator', *map(str, args), '--json'], env=env,
                            cwd=folder / 'app', stdout=subprocess.PIPE, timeout=TIMEOUT)
    assert result.returncode == 0, f'curator {args[0]} ended with {result.returncode}'
    return json.loads(result.stdout)


def check_suggestions(photos):
    """What finds faces and bodies is part of the bundle."""
    for kind in ('crops', 'brighter'):
        problems = json.loads(get(f'/api/{kind}/problems'))['problems']
        assert not problems, f'Suggestions: {problems}'
    found = run_step('finish', photos, suggest_crops=True, suggest_brighter=True)
    assert found['crop_suggestions']['complete'], f'Crops: {found["status"]}'
    assert found['brighter_suggestions']['complete'], f'Brighter faces: {found["status"]}'
    assert "couldn't" not in found['status'], f'Suggestions: {found["status"]}'


def saved_steps(data):
    """{step: how many photos it measured}, with a program that has ended."""
    (file,) = data.glob('*.db')
    db = sqlite3.connect(file)
    try:
        return dict(db.execute('SELECT step, count(*) FROM measurement GROUP BY step'))
    finally:
        db.close()


def check_people(photos):
    """Install what People needs, as the button on the page does, and use it."""
    before = json.loads(get('/api/people/problem'))
    assert before['can_install'], f'People: {before}'
    get('/api/install/people', {})
    installed = wait_for('install')
    assert installed['status'] == 'Installed', installed
    after = json.loads(get('/api/people/problem'))
    assert after['problem'] is None, f'People: {after}'
    people = run_step('people', photos)
    assert people['stats']['faces'] == 1, f'People: {people}'


def check_page():
    """The page, and each script and stylesheet that it refers to. The browser refuses one that has
    another type."""
    page = get('/').decode('utf-8')
    assert '<title>Photo Curator v' in page, 'unexpected start page'
    for tag, attribute, kind in (
            (r'script\b', 'src', 'text/javascript'),
            (r'link\b(?=[^>]*\brel="stylesheet")', 'href', 'text/css')):
        files = re.findall(rf'<{tag}[^>]*\b{attribute}="([^"]+)"', page)
        assert files, f'The page refers to no {kind}'
        for file in files:
            with urllib.request.urlopen(URL + file, timeout=30) as response:      # else an error
                found = response.headers['Content-Type']
                assert response.status == 200 and response.read(), f'{file} is empty'
            assert found == f'{kind}; charset=utf-8', f'{file} is served as {found}, not {kind}'


def check(folder, home, photos, output, install_people):
    check_page()
    support = json.loads(get('/api/shortcuts'))
    assert support['rawpy'], 'RAW support is off'
    assert support['heif'], 'HEIC support is off'

    before = snapshot(photos)
    names = sorted(p.name for p in photos.iterdir())
    culled = sorted(p['name'] for p in run_step('cull', photos)['photos'])
    assert culled == names, f'Cull read {culled}, not {names}'
    groups = run_step('dedup', photos)['stats']['groups']
    assert groups == 4, f'Dedup kept {groups} photos, not 4'
    ranked = [p['name'] for p in run_step('rank', photos)['photos']]
    assert len(ranked) == 4, f'Rank scored {ranked}, not 4 photos'
    assert {'phone.heic', 'camera.rw2'} < set(ranked), f'Rank scored only {ranked}'
    check_suggestions(photos)
    assert not (home / 'data' / 'models').exists(), 'The app installed something by itself'

    get('/api/export', {'profile': 'whatsapp-hd', 'output': str(output), 'topn': 4})
    export = wait_for('export')
    assert export['status'].startswith('Done'), export
    result = export['result']
    assert result['exported'] == 4 and not result['failed'], f'Export: {result}'
    exported = sorted(Path(result['folder']).iterdir())
    expected = [f'{rank:03d}_{Path(name).stem}.jpg' for rank, name in enumerate(ranked, 1)]
    assert [p.name for p in exported] == expected, f'Exported {exported}, not {expected}'
    for path in exported:
        data = path.read_bytes()
        assert data.startswith(b'\xff\xd8') and data.endswith(b'\xff\xd9'), f'{path} is no JPEG'
        assert b'Exif' not in data and b'Panasonic' not in data, f'{path} has metadata'

    checks = command_line(folder, home, 'doctor')['checks']
    assert all(c['result'] == 'ok' for c in checks), f'doctor: {checks}'
    document = command_line(folder, home, 'run', photos, '--output', output, '--suggest-crops',
                            '--suggest-brighter')
    assert not document['warnings'], f'The command line warned: {document["warnings"]}'
    steps = saved_steps(home / 'command line data')
    found = {'lightness' if step.endswith(':lightness') else step.split(':')[0]: count
             for step, count in steps.items() if ':' in step}
    assert found == {'faces': 4, 'lightness': 1, 'bodies': 1}, f'Suggestions measured {steps}'
    chosen = sorted((p for p in document['photos'] if p['rank']), key=lambda p: p['rank'])
    assert [p['name'] for p in chosen] == ranked, f'The command line chose {chosen}, not {ranked}'
    again = sorted(Path(document['export']['folder']).iterdir())
    # Not their bytes: the colour profile in a JPEG has the time the app started.
    assert [(p.name, p.stat().st_size) for p in again] == [
        (p.name, p.stat().st_size) for p in exported], (
        'The command line exported something else than the page')
    if install_people:
        check_people(photos)

    after = snapshot(photos)
    changed = sorted(p for p in {*before, *after} if before.get(p) != after.get(p))
    assert not changed, f'The photo folder changed: {changed}'


def main():
    parser = argparse.ArgumentParser(description='Check that an offline bundle works.')
    parser.add_argument('target', type=Path, help='the archive or the unpacked folder')
    parser.add_argument('--install-people', action='store_true',
                        help='also download what People needs, and run People')
    args = parser.parse_args()
    target = args.target.resolve()
    if port_open():
        sys.exit(f'Port {PORT} is already in use')
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        for name in ('bundle', 'shim', 'home', 'photos', 'exports'):
            (tmp / name).mkdir()
        folder = target if target.is_dir() else unpack(target, tmp / 'bundle')
        make_photos(folder, tmp / 'photos')
        with (tmp / 'launcher.log').open('w+b') as log:
            process = start(folder, tmp / 'shim', tmp / 'home', log, args.install_people)
            try:
                deadline = time.monotonic() + TIMEOUT
                while not port_open():
                    if process.poll() is not None or time.monotonic() > deadline:
                        log.seek(0)
                        sys.exit('The app did not start:\n'
                                 + log.read().decode('utf-8', 'replace'))
                    time.sleep(1)
                check(folder, tmp / 'home', tmp / 'photos', tmp / 'exports', args.install_people)
            finally:
                stop(process)
    print(f'OK: {target.name} starts, and culls, dedups, ranks, looks for crops and '
          'brighter versions, and exports '
          'JPEG, HEIC and RAW, on the page and on the command line'
          + ('. It also installs what People needs' if args.install_people else ''))


if __name__ == '__main__':
    main()
