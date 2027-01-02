"""The command line: the same result as the page, for people and for scripts."""

import dataclasses
import json
import logging
import os
import re
import shlex
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest
from helpers import blurred, raw_photo, save, scene, selected, wait_until

import curator
from curator import cli, export, images, measure, pipeline, store
from curator.folders import folder_problem
from curator.paths import data_folder
from curator.pipeline import DEFAULT_WEIGHTS, Settings
from curator.store import open_store

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope='module')
def samples(tmp_path_factory):
    folder = tmp_path_factory.mktemp('samples')
    # For the examples in the README. Hours apart, so that nothing looks like a burst.
    for hour, (name, img) in enumerate((
            ('1.jpg', scene(1)), ('1 again.png', blurred(scene(1), 0.5)), ('2.jpg', scene(2)),
            ('3.jpg', scene(3)), ('blurry.jpg', blurred(scene(4))), ('phone.heic', scene(5))), 15):
        save(folder / name, img, taken=f'2026:12:24 {hour}:00:00')
    raw_photo(folder / 'camera.rw2')
    return folder


@pytest.fixture
def folder(samples, tmp_path):
    return Path(shutil.copytree(samples, tmp_path / 'photos'))


@pytest.fixture
def output(tmp_path):
    (tmp_path / 'exports').mkdir()
    return tmp_path / 'exports'


@pytest.fixture
def command(capsys):
    """Run a command. Returns the exit code, the standard output and the rest."""
    def run(*args):
        capsys.readouterr()
        try:
            code = cli.main([str(a) for a in args])
        except SystemExit as end:
            code = end.code
        return (code, *capsys.readouterr())
    yield run
    logging.getLogger().handlers[:] = [
        h for h in logging.getLogger().handlers if not isinstance(h.formatter, cli._Printable)]


@pytest.fixture
def as_json(command):
    """Run a command with --json. Returns the exit code and the document."""
    def run(*args):
        code, out, _ = command(*args, '--json')
        assert out.isascii()
        return code, json.loads(out)
    return run


def reasons(document):
    return {p['name']: p['reason'] for p in document['photos']}


def runs():
    """(outcome, message, settings, decisions, whether it has an end) of each run."""
    with open_store() as saved:
        return [(outcome, message, json.loads(settings), json.loads(decisions or '[]'), ended)
                for outcome, message, settings, decisions, ended in saved._query(
                    'SELECT outcome, message, settings, decisions, ended >= started '
                    'FROM run ORDER BY id')]


# ------------------------------------------------------- the same result as the page

def test_the_same_photos_as_god_mode(folder, cull, dedup, rank, client, as_json):
    cull(folder, rescue=True)
    dedup(folder)
    rank(folder)
    page = client.get('/api/progress/rank').json['photos']
    code, document = as_json('run', folder)
    assert code == 0 and len(page) == 5
    assert selected(document) == [p['name'] for p in page]
    scores = {p['name']: p['score'] for p in document['photos']}
    assert [scores[p['name']] for p in page] == [float(p['score']) for p in page]


def test_marks_from_the_page_count(folder, cull, client, as_json):
    cull(folder)
    client.post('/api/toggle-status', json={'path': str(folder / '2.jpg'), 'tier': 'blurry'})
    _, document = as_json('run', folder)
    (photo,) = [p for p in document['photos'] if p['name'] == '2.jpg']
    assert (photo['reason'], photo['tier'], photo['marked']) == ('blurry', 'blurry', True)


def test_the_page_has_the_definition_of_the_app(tmp_path, client, command, monkeypatch):
    def on_the_page():
        html = client.get('/').get_data(as_text=True)
        return json.loads(re.search(r'const SETTINGS=(.*);', html)[1])
    assert on_the_page() == json.loads(json.dumps(pipeline.described()))
    monkeypatch.setitem(pipeline.SETTINGS, 'top', dataclasses.replace(
        pipeline.SETTINGS['top'], limits=(1, 7)))
    assert on_the_page()['topn'] == {'default': 50, 'min': 1, 'max': 7}
    assert client.post('/api/weights', json={'topn': 8}).status_code == 400
    assert client.post('/api/weights', json={'topn': 7}).status_code == 200
    assert command('run', tmp_path, '--top', 8)[0] == 2


def test_the_page_has_no_copy_of_the_definition():
    """What a wrong default in a variable of the script does is in browser_smoke.py."""
    html = ''.join((ROOT / 'web' / file).read_text(encoding='utf-8')
                   for file in ('templates/page.html', 'static/page.js'))
    controls = [(re.search(r'id="(.*?)"', tag)[1], tag) for tag in re.findall(r'<input[^>]*>', html)]
    assert {'opt', 'topn', 'w_${k}', 'alike', 'cAdaptive', 'cRescue'} <= {c for c, _ in controls}
    for name, tag in controls:
        if name != '${id}':                  # the two for the dates, which count sessions
            assert not re.search(r'\b(min|max|value)="[\d.]|\schecked\b', tag), tag
    assert 'DEFAULTS' not in html
    (pairs,) = re.findall(r'<select id="pairMode".*?</select>', html, re.DOTALL)
    assert tuple(re.findall(r'<option value="(\w+)"', pairs)) == pipeline.SETTINGS['pairs'].choices
    assert next(iter(export.PROFILES)) == Settings().profile
    assert f'<title>Photo Curator v{curator.__version__}</title>' in html


def test_every_option_is_used(folder, as_json):
    code, document = as_json(
        'run', folder, '--top', 2, '--strictness', 0.6, '--similarity', 0.95, '--no-adaptive',
        '--no-rescue', '--type', 'EXT:JPG', '--pairs', 'raw', '--profile', 'originals',
        '--weight', 'sharpness=50', '--weight', 'color=0')
    assert code == 0
    assert document['settings'] == {
        'strictness': 0.6, 'adaptive': False, 'rescue': False, 'similarity': 0.95,
        'type': 'ext:jpg', 'pairs': 'raw', 'top': 2, 'profile': 'originals',
        'original_names': False,
        'people_coverage': 0, 'alike': 0.4, 'suggest_crops': False,
            'suggest_brighter': False, 'start': None, 'end': None,
        'weights': {**DEFAULT_WEIGHTS, 'sharpness': 50, 'color': 0}}
    assert len(selected(document)) == 2
    assert reasons(document)['phone.heic'] == 'other type'


def decide_about(folder, **choices):
    with open_store() as saved:
        for name, choice in choices.items():
            saved.set_decision(folder / name, choice)


def test_what_the_user_decided(folder, command, as_json):
    _, before = as_json('run', folder, '--top', 2)
    best = selected(before)[0]
    assert all(p['decided'] is None for p in before['photos'])
    decide_about(folder, **{best: 'removed', 'blurry.jpg': 'included', 'phone.heic': 'included'})
    code, document = as_json('run', folder, '--top', 2, '--type', 'jpg')
    photos = {p['name']: p for p in document['photos']}
    assert code == 0 and best not in selected(document) and 'blurry.jpg' in selected(document)
    assert (photos[best]['reason'], photos[best]['decided']) == ('removed', 'removed')
    assert (photos['blurry.jpg']['detail'], photos['blurry.jpg']['decided']) == (
        'you included it', 'included')
    assert (photos['phone.heic']['reason'], photos['phone.heic']['decided']) == (
        'other type', 'included')
    assert ('Included by you: 1. 1 photo that you included could not be selected. '
            'Removed by you: 1.') in document['message']
    assert runs()[-1][3] == document['photos']

    code, out, err = command('run', folder, '--top', 2, '--type', 'jpg')
    assert '(you included it)' in out
    assert 'Included by you, but not selected:\n  phone.heic: other type' in out
    assert 'Removed by you: 1.' in err


def test_original_names(folder, output, as_json):
    code, document = as_json('run', folder, '--output', output, '--top', 3, '--original-names')
    assert code == 0 and document['settings']['original_names'] is True
    (created,) = output.iterdir()
    assert sorted(p.name for p in created.iterdir()) == sorted(
        f'{Path(name).stem}.jpg' for name in selected(document))
    assert document['export']['notes'] == []


def test_original_names_that_clash(tmp_path, output, as_json):
    for name, seed in (('a.jpg', 1), ('a.png', 2), ('b.jpg', 3)):
        save(tmp_path / 'photos' / name, scene(seed))
    _, document = as_json('run', tmp_path / 'photos', '--output', output, '--original-names')
    (created,) = output.iterdir()
    assert sorted(p.name for p in created.iterdir()) == ['a 2.jpg', 'a.jpg', 'b.jpg']
    _, second = [name for name in selected(document) if name.startswith('a.')]
    assert document['export']['notes'] == [
        {'name': second, 'note': 'exported as a 2.jpg, because a better ranked photo has the '
                                 'same name'}]


# ------------------------------------------------------------------------- refusals

@pytest.mark.parametrize('options, message', [
    (['--strictness', '1.7'], 'from 0.6 to 1.6'), (['--strictness', 'nan'], 'from 0.6 to 1.6'),
    (['--similarity', '0.4'], 'from 0.5 to 0.95'), (['--top', '0'], 'from 1 to 500'),
    (['--top', '2.5'], 'whole number'), (['--type', 'gif'], 'ext:nef'),
    (['--type', 'ext:gif'], 'ext:nef'), (['--pairs', 'none'], '--pairs'),
    (['--weight', 'sharpness=51'], 'from 0 to 50'), (['--weight', 'taste=3'], 'aesthetic'),
    (['--profile', 'tiktok'], 'whatsapp-hd'), (['--output', 'missing'], 'does not exist'),
    (['--output', ''], 'output folder'), (['--alike', '0.5'], '--people-coverage'),
    (['--alike', '0.5', '--people-coverage', '0'], 'no effect alone'),
    (['--people-coverage', '11'], 'from 0 to 10'), (['--people-coverage', '-1'], 'from 0 to 10'),
    (['--people-coverage', '--alike', '0.29'], 'from 0.3 to 0.6')])
def test_wrong_options_are_refused_first(folder, command, monkeypatch, options, message):
    monkeypatch.setattr(measure, '_STEPS', {})        # measuring would fail
    code, out, err = command('run', folder, *options, '--json')
    assert (code, out) == (2, '') and message in err
    assert not data_folder().exists()


@pytest.mark.parametrize('inside', ['.', 'exports'])
def test_an_output_folder_in_the_photo_folder_is_refused(folder, command, inside):
    (folder / inside).mkdir(exist_ok=True)
    before = sorted(folder.rglob('*'))
    code, out, err = command('run', folder, '--output', folder / inside)
    assert (code, out) == (2, '') and 'never writes there' in err
    assert sorted(folder.rglob('*')) == before and not data_folder().exists()


def test_a_missing_photo_folder_is_refused(tmp_path, command):
    code, out, err = command('run', tmp_path / 'missing')
    assert (code, out) == (2, '') and str(tmp_path / 'missing') in err
    assert err == f"{folder_problem(str(tmp_path / 'missing'))}\n"


def test_a_photo_folder_with_the_data_is_refused(folder, command, monkeypatch):
    monkeypatch.setenv('PHOTOCURATOR_DATA', str(folder / 'data'))
    code, out, err = command('run', folder)
    assert (code, out) == (2, '') and 'PHOTOCURATOR_DATA' in err
    assert not (folder / 'data').exists()


# --------------------------------------------------------------------------- output

def test_the_readable_list(folder, command):
    code, out, err = command('run', folder)
    assert code == 0
    lines = out.splitlines()
    assert len(lines) == 5
    assert all(re.fullmatch(r' +\d  +\d+\.\d  \S.*', line) for line in lines)
    assert 'Selected 5 of 7 photos.' in err and 'Culling 1/7' in err


def test_an_export(folder, output, as_json):
    code, document = as_json('run', folder, '--output', output, '--top', 3)
    assert code == 0
    (created,) = output.iterdir()
    assert created.name == 'photos - WhatsApp HD'
    assert document['export']['folder'] == str(created) and document['export']['exported'] == 3
    assert sorted(p.name for p in created.iterdir()) == [
        f'{n:03d}_{Path(name).stem}.jpg' for n, name in enumerate(selected(document), 1)]


def test_an_export_of_the_original_files(folder, output, as_json):
    _, document = as_json('run', folder, '--output', output, '--profile', 'originals')
    for rank, name in enumerate(selected(document), 1):
        copy = output / 'photos - Original files' / f'{rank:03d}_{name}'
        assert copy.read_bytes() == (folder / name).read_bytes()


def test_an_unreadable_photo(folder, command, as_json):
    (folder / 'broken.jpg').write_bytes(b'not a photo')
    code, document = as_json('run', folder)
    assert code == 3 and document['outcome'] == 'finished' and len(selected(document)) == 5
    (broken,) = [p for p in document['photos'] if p['name'] == 'broken.jpg']
    assert (broken['reason'], broken['detail']) == ('unreadable', measure.UNREADABLE)
    code, out, err = command('run', folder)
    assert code == 3 and f'broken.jpg: {measure.UNREADABLE}' in out
    assert '1 photo could not be read' in err


def fail_for(name, monkeypatch):
    write = export._write_jpeg

    def fail(source, *rest):
        if name in (None, source.name):
            raise OSError(28, 'No space left on device')
        return write(source, *rest)
    monkeypatch.setattr(export, '_write_jpeg', fail)


def test_a_photo_that_is_not_exported(folder, output, command, monkeypatch):
    fail_for('2.jpg', monkeypatch)
    code, out, err = command('run', folder, '--output', output)
    assert code == 3 and '2.jpg: No space left' in out and 'could not be exported' in err


def test_nothing_is_exported(folder, output, as_json, monkeypatch):
    fail_for(None, monkeypatch)
    code, document = as_json('run', folder, '--output', output)
    assert code == 1 and document['outcome'] == 'failed' and len(document['export']['failed']) == 5
    assert list(output.iterdir()) == []


def test_nothing_to_select(folder, tmp_path, command, as_json):
    (tmp_path / 'empty').mkdir()
    code, out, err = command('run', tmp_path / 'empty')
    assert (code, out) == (1, '') and 'no photos' in err
    code, document = as_json('run', folder, '--type', 'ext:nef')
    assert code == 1 and 'can be selected' in document['message'] and len(document['photos']) == 7


ODD = ['caf\u00e9.jpg', 'red \x1b[31m.jpg', 'two\nlines.jpg', 'left\u202egpj.jpg']


@pytest.mark.skipif(os.name == 'nt', reason='Windows has no such names')
def test_odd_names(tmp_path, command, as_json):
    for seed, name in enumerate(ODD):
        save(tmp_path / 'photos' / 'x.jpg', scene(seed)).rename(tmp_path / 'photos' / name)
    (tmp_path / 'photos' / 'broken\x1b[2J.jpg').write_bytes(b'not a photo')
    code, document = as_json('run', tmp_path / 'photos')
    assert code == 3 and sorted(selected(document)) == sorted(ODD)
    _, out, err = command('run', tmp_path / 'photos')
    assert not set('\x1b\u202e\r') & set(out + err)
    assert 'caf\u00e9.jpg' in out and 'red \\x1b[31m.jpg' in out and 'two\\nlines.jpg' in out
    assert 'broken\\x1b[2J.jpg' in out and len(out.splitlines()) == 7


def test_messages_from_the_modules_are_escaped(command, capsys, monkeypatch):
    monkeypatch.setattr(logging.getLogger(), 'handlers', [])     # as in a new process
    command('doctor')
    logging.getLogger('curator.export').warning('export failed for \x1b[2J')
    assert 'export failed for \\x1b[2J' in capsys.readouterr().err


def test_an_error_has_no_traceback(folder, command, monkeypatch):
    """The log of the page has it, but the command only prints the message."""
    rank = measure._STEPS['rank']

    def defect(path):
        return {}['no such key'] if path.name == '2.jpg' else rank(path)
    monkeypatch.setattr(logging.getLogger(), 'handlers', [])     # as in a new process
    monkeypatch.setitem(measure._STEPS, 'rank', defect)
    code, _, err = command('run', folder)
    assert code == 3 and "Traceback" not in err and 'in defect' not in err
    assert f"could not measure {folder / '2.jpg'}: 'no such key'" in err.splitlines()


def test_photos_that_this_computer_cannot_read(folder, as_json, monkeypatch):
    monkeypatch.setattr(images, 'HAS_RAWPY', False)
    monkeypatch.setattr('curator.folders.IMG_EXTS', {'.jpg', '.png', '.heic'})
    code, document = as_json('run', folder)
    assert code == 0 and len(document['photos']) == 6
    (warning,) = document['warnings']
    assert 'pip install rawpy' in warning


# ------------------------------------------------------------------ the saved data

def test_damaged_data(folder, as_json):
    data_folder().mkdir(parents=True)
    (data_folder() / store.FILE_NAME).write_bytes(b'no database' * 100)
    code, document = as_json('run', folder)
    assert code == 0 and 'was damaged' in document['warnings'][0]


def newer_version():
    open_store().close()
    db = sqlite3.connect(data_folder() / store.FILE_NAME)
    db.execute('PRAGMA user_version = 99')
    db.commit()
    db.close()


def test_data_that_cannot_be_used(folder, as_json, command):
    newer_version()
    code, document = as_json('run', folder)
    assert code == 1 and document['outcome'] == 'failed' and 'newer version' in document['message']
    code, out, err = command('run', folder)
    assert (code, out) == (1, '') and 'newer version' in err


def test_records(folder, output, command, monkeypatch):
    command('run', folder, '--output', output, '--top', 2)
    command('run', folder, '--type', 'ext:nef')
    monkeypatch.setattr('curator.cli.export_photos', lambda *_, **__: (_ for _ in ()).throw(
        OSError(13, 'Permission denied', str(output))))
    assert command('run', folder, '--output', output)[0] == 1
    finished, nothing, failed = runs()
    outcome, message, settings, decisions, ended = finished
    assert outcome == 'finished' and 'Exported 2' in message and ended
    assert settings['top'] == 2 and settings['folder'] == str(folder)
    assert settings['output'] == str(output) and settings['weights'] == DEFAULT_WEIGHTS
    assert len(decisions) == 7 and sum(d['reason'] == 'selected' for d in decisions) == 2
    assert nothing[0] == 'failed' and len(nothing[3]) == 7
    assert failed[0] == 'failed' and 'Permission denied' in failed[1] and failed[4]


def test_a_record_of_an_unexpected_error(folder, command, monkeypatch):
    monkeypatch.setattr('curator.cli.run', lambda *_: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        command('run', folder)
    ((outcome, _, _, _, ended),) = runs()
    assert outcome == 'failed' and ended


# -------------------------------------------------------------------------- Ctrl-C

# Pauses at the third photo until the file `go` exists.
_PAUSED = '''
import sys, time
from pathlib import Path
from curator import cli, export, images, pipeline, workers
workers.photos_at_once = lambda: 1
def pause(module, name):
    function, calls = getattr(module, name), []
    def wrapper(*args):
        calls.append(args)
        if len(calls) == 3:
            Path(sys.argv[1], 'ready').touch()
            while not Path(sys.argv[1], 'go').exists():
                time.sleep(0.01)
        return function(*args)
    setattr(module, name, wrapper)
pause(*{'measuring': (images, 'imread_bgr'), 'export': (export, '_write_jpeg')}[sys.argv[2]])
sys.exit(cli.main(sys.argv[3:]))
'''


def interrupt(tmp_path, during, *args, times=1):
    """Press Ctrl-C while the third photo is measured or exported."""
    control = tmp_path / 'control'
    control.mkdir()
    windows = os.name == 'nt'
    process = subprocess.Popen(
        [sys.executable, '-c', _PAUSED, str(control), during, *map(str, args)], cwd=ROOT,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding='utf-8',
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if windows else 0)
    try:
        wait_until(lambda: (control / 'ready').exists() or process.poll() is not None)
        for _ in range(times):
            process.send_signal(signal.CTRL_BREAK_EVENT if windows else signal.SIGINT)
            time.sleep(0.5)
        if times == 1:
            (control / 'go').touch()
        out, err = process.communicate(timeout=60)
        return process.returncode, out, err
    finally:
        process.kill()


def test_ctrl_c_while_measuring(folder, output, tmp_path, as_json, monkeypatch, one_at_a_time):
    code, out, err = interrupt(tmp_path, 'measuring', 'run', folder, '--output', output, '--json')
    assert code == 130 and 'run the same command again to continue' in err
    document = json.loads(out)
    assert document['outcome'] == 'interrupted' and document['export'] is None
    assert list(output.iterdir()) == []
    ((outcome, _, _, _, ended),) = runs()
    assert outcome == 'interrupted' and ended

    measured, function = [], measure._STEPS['cull']
    monkeypatch.setitem(measure._STEPS, 'cull',
                        lambda path: measured.append(path.name) or function(path))
    assert as_json('run', folder)[0] == 0
    assert measured == sorted(p.name for p in folder.iterdir())[3:]


def test_ctrl_c_during_the_export(folder, output, tmp_path):
    code, out, err = interrupt(tmp_path, 'export', 'run', folder, '--output', output, '--json')
    assert code == 130 and 'Stopped during the export' in err
    document = json.loads(out)
    (created,) = output.iterdir()
    assert document['export']['stopped'] and document['export']['folder'] == str(created)
    assert sorted(p.name for p in created.iterdir()) == [
        f'{n:03d}_{Path(name).stem}.jpg' for n, name in enumerate(selected(document)[:3], 1)]
    ((outcome, _, _, decisions, _),) = runs()
    assert outcome == 'interrupted' and len(decisions) == 7


def test_a_second_ctrl_c_ends_it_at_once(folder, tmp_path):
    code, out, _ = interrupt(tmp_path, 'measuring', 'run', folder, times=2)
    assert code not in (0, 130) and out == ''


# -------------------------------------------------------------------------- doctor

def test_doctor(command, as_json):
    code, out, err = command('doctor')
    assert (code, err) == (0, '')
    assert [line.split()[0] for line in out.splitlines()] == ['ok'] * 8
    assert curator.__version__ in out and str(data_folder()) in out
    code, document = as_json('doctor')
    assert code == 0 and document['ok'] and len(document['checks']) == 8


@pytest.mark.parametrize('flag, library', [('HAS_RAWPY', 'rawpy'), ('HAS_HEIF', 'pillow-heif')])
def test_doctor_without_a_library(command, monkeypatch, flag, library):
    monkeypatch.setattr(images, flag, False)
    code, out, _ = command('doctor')
    (line,) = [line for line in out.splitlines() if line.startswith('warning')]
    assert code == 0 and f'pip install {library}' in line


def test_doctor_without_a_data_folder(command, tmp_path, monkeypatch):
    (tmp_path / 'file').write_text('in the way')
    monkeypatch.setenv('PHOTOCURATOR_DATA', str(tmp_path / 'file' / 'data'))
    code, out, _ = command('doctor')
    (line,) = [line for line in out.splitlines() if line.startswith('failed')]
    assert code == 1 and str(tmp_path / 'file' / 'data') in line


@pytest.mark.skipif(os.name == 'nt' or os.geteuid() == 0,
                    reason='permissions do not restrict this user')
def test_doctor_with_data_that_cannot_be_written(command):
    open_store().close()
    for file in data_folder().glob(store.FILE_NAME + '*'):
        file.chmod(0o400)
    code, out, _ = command('doctor')
    assert code == 1 and str(data_folder()) in out


# ------------------------------------------------------------------ as users run it

def test_a_missing_library_is_explained(tmp_path):
    """For someone who runs the source without installing what it needs."""
    result = subprocess.run([sys.executable, '-I', '-S', '-c', (
        f'import sys, runpy; sys.path.insert(0, {str(ROOT)!r}); '
        'runpy.run_module("curator", run_name="__main__")')], capture_output=True, text=True)
    assert result.returncode == 1 and 'pip install -r requirements.txt' in result.stderr
    assert 'Traceback' not in result.stderr


def readme_commands():
    text = (ROOT / 'README.md').read_text(encoding='utf-8')
    section = re.search(r'^## Command line$(.*?)^## ', text, re.M | re.S)
    blocks = re.findall(r'```bash\n(.*?)```', section[1], re.S)
    return [line for block in blocks for line in block.splitlines() if line.strip()]


@pytest.mark.parametrize('line', readme_commands())
def test_the_examples_in_the_readme(line, samples, tmp_path):
    shutil.copytree(samples, tmp_path / 'Pictures' / 'Christmas')
    (tmp_path / 'Desktop').mkdir()
    words = shlex.split(line, comments=True)
    python, words = words[0], [w.replace('~', str(tmp_path), 1) for w in words[1:]]
    assert python in ('python', 'python3')
    to_file = words[words.index('>') + 1] if '>' in words else None
    words = words[:words.index('>')] if to_file else words
    result = subprocess.run([sys.executable, *words], cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    if '--json' in words:
        assert json.loads(result.stdout)
