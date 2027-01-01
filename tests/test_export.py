"""Exports go to a new folder that the user chose the place for, in rank order,
and only complete photos end up in it."""

import errno
import os
import re
import shutil
import threading
from pathlib import Path

import pytest
from helpers import raw_photo, save, scene, snapshot, the_entry
from page_helpers import wait_for_export, whole_page
from PIL import Image

from curator import export as export_module
from curator import workers
from curator.export import (NOTE_RENAMED, PROFILES, downloads_folder, export_photos, names_for,
                            output_problem)
from curator.folders import list_images
from curator.pipeline import to_apply
from curator.ranking import PhotoScoreV3
from curator.store import open_store
from web import steps, system


@pytest.fixture
def folder(tmp_path, app):
    """Three ranked photos. Best first by default: raw.rw2, b.heic, a.jpg."""
    folder = tmp_path / 'Christmas'
    paths = {'a.jpg': save(folder / 'a.jpg', scene(1)),
             'b.heic': save(folder / 'b.heic', scene(2)),
             'raw.rw2': raw_photo(folder / 'raw.rw2')}
    values = {'a.jpg': dict(sharpness=90, color=10),
              'b.heic': dict(sharpness=50, color=70),
              'raw.rw2': dict(sharpness=70, color=70, composition=50)}
    app.state['rank'].update(src_folder=str(folder), place=os.path.realpath(folder), photos=paths)
    app.state['rank']['scores'] = [PhotoScoreV3(name, str(path), **values[name])
                                   for name, path in paths.items()]
    return folder


@pytest.fixture
def output(tmp_path):
    (tmp_path / 'exports').mkdir()
    return tmp_path / 'exports'


def files(folder):
    """Every name in it, hidden ones too: nothing half finished may stay."""
    return sorted(p.name for p in Path(folder).iterdir())


def link(path, target):
    try:
        path.symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip('this system does not allow creating symlinks')
    return path


# ------------------------------------------------------------------ output folder

def test_an_output_folder_is_needed(folder, output):
    assert 'Choose an output folder' in output_problem('', folder)
    assert 'does not exist' in output_problem(str(output / 'missing'), folder)
    save(output / 'a.jpg', scene(1))
    assert 'does not exist' in output_problem(str(output / 'a.jpg'), folder)
    assert output_problem(str(output), folder) is None


def test_the_photo_folder_is_refused(folder):
    (folder / 'sub' / 'deeper').mkdir(parents=True)
    for refused in (folder, folder / 'sub', folder / 'sub' / 'deeper',
                    folder / 'sub' / '..', folder.parent / 'exports' / '..' / 'Christmas'):
        (folder.parent / 'exports').mkdir(exist_ok=True)
        assert 'never writes there' in output_problem(str(refused), folder), refused


def test_links_do_not_hide_the_photo_folder(folder, tmp_path):
    (folder / 'sub').mkdir()
    to_photos = link(tmp_path / 'link', folder)
    to_sub = link(tmp_path / 'link to sub', folder / 'sub')
    for refused in (to_photos, to_photos / 'sub', to_sub):
        assert output_problem(str(refused), folder), refused
    # Also when the photo folder was chosen through the link.
    assert output_problem(str(folder / 'sub'), to_photos)


def test_a_link_out_of_the_photo_folder_is_fine(folder, output):
    """What counts is where the files end up."""
    assert output_problem(str(link(folder / 'elsewhere', output)), folder) is None


def test_letter_case_does_not_hide_the_photo_folder(folder):
    other_case = folder.with_name('cHRISTMAS')
    if not other_case.is_dir():
        pytest.skip('folders that differ in letter case are different ones here')
    (folder / 'sub').mkdir()
    assert output_problem(str(other_case), folder)
    assert output_problem(str(other_case / 'SUB'), folder)


def test_a_folder_with_a_similar_name_is_fine(folder):
    folder.with_name('Christmas 2').mkdir()
    assert output_problem(str(folder.with_name('Christmas 2')), folder) is None


def test_exporting_next_to_the_photo_folder(folder, export):
    before = snapshot(folder)
    result = export(folder.parent)
    assert result['folder'] == str(folder.parent / 'Christmas - WhatsApp HD')
    assert snapshot(folder) == before


# ---------------------------------------------------------------- what is exported

def test_names_and_order(folder, output, export):
    result = export(output, topn=2)
    assert result == {'folder': str(output / 'Christmas - WhatsApp HD'), 'total': 2,
                      'exported': 2, 'stopped': False, 'failed': [], 'notes': []}
    assert files(result['folder']) == ['001_raw.jpg', '002_b.jpg']
    with Image.open(Path(result['folder'], '002_b.jpg')) as img:
        assert (img.format, img.size) == ('JPEG', (800, 600))


def test_photos_with_the_same_name_do_not_clash(folder, output):
    save(folder / 'a.png', scene(3))
    result = export_photos([folder / 'a.jpg', folder / 'a.png'], folder, output,
                           PROFILES['whatsapp-hd'])
    assert files(result.folder) == ['001_a.jpg', '002_a.jpg']


def test_original_names(folder, output):
    paths = [folder / 'b.heic', folder / 'a.jpg']
    result = export_photos(paths, folder, output, PROFILES['whatsapp-hd'], original_names=True)
    assert files(result.folder) == ['a.jpg', 'b.jpg'] and result.notes == []
    result = export_photos(paths, folder, output, PROFILES['originals'], original_names=True)
    assert files(result.folder) == ['a.jpg', 'b.heic'] and result.notes == []
    assert Path(result.folder, 'b.heic').read_bytes() == (folder / 'b.heic').read_bytes()


def test_the_better_photo_keeps_a_name_that_two_would_get(folder, output):
    save(folder / 'a.png', scene(3))
    result = export_photos([folder / 'a.png', folder / 'b.heic', folder / 'a.jpg'], folder, output,
                           PROFILES['whatsapp-hd'], original_names=True)
    assert files(result.folder) == ['a 2.jpg', 'a.jpg', 'b.jpg']
    assert result.notes == [{'name': 'a.jpg', 'note': NOTE_RENAMED.format(name='a 2.jpg')}]
    with Image.open(Path(result.folder, 'a.jpg')) as first, Image.open(folder / 'a.png') as source:
        assert first.size == source.size
    # Exact copies keep their extensions, so these two don't clash.
    result = export_photos([folder / 'a.png', folder / 'a.jpg'], folder, output,
                           PROFILES['originals'], original_names=True)
    assert files(result.folder) == ['a.jpg', 'a.png'] and result.notes == []


def names(profile, *photos):
    return names_for([Path(name) for name in photos], PROFILES[profile], original=True)


def test_which_names_clash():
    assert names_for([Path('b.heic'), Path('a.jpg')], PROFILES['whatsapp-hd']) == [
        '001_b.jpg', '002_a.jpg']
    assert names('whatsapp-hd', 'IMG_1.JPG', 'IMG_1.CR2') == ['IMG_1.jpg', 'IMG_1 2.jpg']
    # Only the case differs: one file on macOS and Windows.
    assert names('originals', 'a.jpg', 'A.JPG', 'b.jpg') == ['a.jpg', 'A 2.JPG', 'b.jpg']
    # And an accent that is written in another way.
    assert names('originals', 'caf\u00e9.jpg', 'cafe\u0301.jpg')[1] == 'cafe\u0301 2.jpg'
    # A photo whose name is its own alone keeps it, also if it looks like a number.
    assert names('whatsapp-hd', 'a.heic', 'a.jpg', 'a 2.jpg') == ['a.jpg', 'a 3.jpg', 'a 2.jpg']
    assert names('whatsapp-hd', 'a.heic', 'a.jpg', 'a.png', 'a 3.jpg') == [
        'a.jpg', 'a 2.jpg', 'a 4.jpg', 'a 3.jpg']
    assert names('whatsapp-hd', 'x.tar.png', 'x.tar.jpg') == ['x.tar.jpg', 'x.tar 2.jpg']


def test_a_name_with_a_number_is_there_if_the_first_photo_fails(folder, output):
    (folder / 'a.png').write_bytes(b'not a photo')
    result = export_photos([folder / 'a.png', folder / 'a.jpg'], folder, output,
                           PROFILES['whatsapp-hd'], original_names=True)
    assert files(result.folder) == ['a 2.jpg'] and [f['name'] for f in result.failed] == ['a.png']


def test_original_names_from_the_page(folder, output, client, export):
    result = export(output, topn=2, original_names=True)
    assert files(result['folder']) == ['b.jpg', 'raw.jpg']
    result = export(output, topn=2, original_names=False)
    assert files(result['folder']) == ['001_raw.jpg', '002_b.jpg']
    for wrong in ('yes', 1, None):
        answer = client.post('/api/export', json={'profile': 'whatsapp-hd', 'output': str(output),
                                                  'original_names': wrong})
        assert answer.status_code == 400 and 'true or false' in answer.json['error']
    assert len(files(output)) == 2


def test_asking_for_more_than_there_is(folder, output, export):
    assert export(output, topn=50)['exported'] == 3


def test_original_files_are_exact_copies(folder, output, export):
    (folder / 'raw.rw2').chmod(0o444)       # must not get in the way of the copy
    result = export(output, 'originals')
    assert result['folder'] == str(output / 'Christmas - Original files')
    assert files(result['folder']) == ['001_raw.rw2', '002_b.heic', '003_a.jpg']
    for copy in Path(result['folder']).iterdir():
        original = folder / copy.name[4:]
        assert copy.read_bytes() == original.read_bytes()
        assert copy.stat().st_mtime == pytest.approx(original.stat().st_mtime, abs=0.01)


def test_weights_change_the_order(folder, output, export, client):
    only_sharpness = dict.fromkeys(('aesthetic', 'composition', 'technical', 'color'), 0)
    ranked = client.post('/api/weights', json={
        'weights': {**only_sharpness, 'sharpness': 1}, 'topn': 3}).json['photos']
    assert [p['name'] for p in ranked] == ['a.jpg', 'raw.rw2', 'b.heic']
    assert [p['score'] for p in ranked] == ['90.0', '70.0', '50.0']
    assert files(export(output, 'originals', topn=1)['folder']) == ['001_a.jpg']


def test_removed_photos_are_skipped_until_restored(folder, output, export, client):
    result = client.post('/api/decision', json={'path': str(folder / 'raw.rw2'), 'choice': 'removed'}).json
    assert result['removed'] == 1
    assert [p['name'] for p in result['photos']] == ['b.heic', 'a.jpg']
    assert files(export(output, 'originals')['folder']) == ['001_b.heic', '002_a.jpg']

    result = client.post('/api/decision', json={'restore': True}).json
    assert (result['removed'], len(result['photos'])) == (0, 3)


# -------------------------------------------------------------------- a new folder

def test_exporting_twice_leaves_the_first_export_alone(folder, output, export):
    first = Path(export(output)['folder'])
    (first / 'my edit.jpg').write_bytes(b'hours of work')
    (first / '001_raw.jpg').write_bytes(b'edited')
    before = snapshot(first)
    second = export(output)
    assert second['folder'] == str(output / 'Christmas - WhatsApp HD 2')
    assert files(second['folder']) == ['001_raw.jpg', '002_b.jpg', '003_a.jpg']
    assert export(output)['folder'].endswith(' 3')
    assert snapshot(first) == before


def test_whatever_has_the_folders_name_stays(folder, output, export):
    (output / 'Christmas - WhatsApp HD').write_text('a file, not a folder')
    assert export(output)['folder'].endswith('HD 2')
    assert (output / 'Christmas - WhatsApp HD').read_text() == 'a file, not a folder'


@pytest.mark.parametrize('chosen', ['', '  ', None])
def test_without_an_output_folder(folder, app, client, export, monkeypatch, chosen):
    """Straight into a folder with today's date in the downloads."""
    monkeypatch.setattr(app, 'dated_name', lambda: '2026-12-29_Photo_Curator_Photos')
    downloads = export_module.downloads_folder()
    (downloads / 'other.txt').write_text('stays')
    first = export(chosen or '')
    assert first['folder'] == str(downloads / '2026-12-29_Photo_Curator_Photos')
    assert files(first['folder']) == ['001_raw.jpg', '002_b.jpg', '003_a.jpg']
    assert export('')['folder'].endswith('_Photo_Curator_Photos 2')
    assert (downloads / 'other.txt').read_text() == 'stays' and len(list(downloads.iterdir())) == 3


def test_the_date_in_the_name():
    assert re.fullmatch(r'\d{4}-\d\d-\d\d_Photo_Curator_Photos', export_module.dated_name())


@pytest.mark.parametrize('where, reason', [
    ('Christmas', 'never writes there'), ('missing', 'does not exist')])
def test_downloads_that_cannot_be_used(folder, client, app, monkeypatch, where, reason):
    """They are the photo folder, or there are none."""
    monkeypatch.setattr(export_module, 'downloads_folder', lambda: folder.parent / where)
    before = snapshot(folder.parent)
    response = client.post('/api/export', json={'profile': 'whatsapp-hd', 'topn': 2})
    assert response.status_code == 400 and reason in response.json['error']
    assert snapshot(folder.parent) == before


@pytest.mark.skipif(os.name == 'nt', reason='Windows has it in the registry')
def test_where_the_downloads_are(tmp_path, monkeypatch):
    """The real function: this file imported it before the fixture `app` replaced it."""
    monkeypatch.setattr(Path, 'home', lambda: tmp_path)
    monkeypatch.delenv('XDG_CONFIG_HOME', raising=False)
    monkeypatch.setattr(export_module.sys, 'platform', 'linux')
    assert downloads_folder() == tmp_path / 'Downloads'
    (tmp_path / '.config').mkdir()
    (tmp_path / '.config' / 'user-dirs.dirs').write_text(
        '# a comment\nXDG_DOWNLOAD_DIR="$HOME/Transferências"\n', encoding='utf-8')
    assert downloads_folder() == tmp_path / 'Transferências'
    monkeypatch.setattr(export_module.sys, 'platform', 'darwin')
    assert downloads_folder() == tmp_path / 'Downloads'


# ------------------------------------------------------------------------ failures

def test_failed_photos_are_named_and_the_rest_is_exported(folder, output, export):
    (folder / 'raw.rw2').unlink()
    (folder / 'a.jpg').write_bytes(b'not a photo')
    result = export(output)
    assert (result['exported'], result['total']) == (1, 3)
    assert result['failed'] == [
        {'name': 'raw.rw2', 'reason': 'the file is no longer there'},
        {'name': 'a.jpg', 'reason': 'the file is damaged or not a photo'}]
    assert files(result['folder']) == ['002_b.jpg']


def test_the_log_says_where_an_export_failed(folder, output, monkeypatch, caplog):
    def defect(*args, **options):
        return {}['no such key']
    monkeypatch.setattr(export_module, '_write_jpeg', defect)
    result = export_photos([folder / 'a.jpg'], folder, output, PROFILES['whatsapp-hd'])
    assert result.failed == [{'name': 'a.jpg', 'reason': "'no such key'"}]
    entry = the_entry(caplog, 'curator.export')
    assert entry.getMessage() == f"export failed for {folder / 'a.jpg'}: 'no such key'"
    assert entry.levelname == 'WARNING' and entry.exc_info[0] is KeyError
    assert 'in defect' in caplog.text


def test_a_cut_off_photo_is_not_exported(folder, output, export):
    data = (folder / 'a.jpg').read_bytes()
    (folder / 'a.jpg').write_bytes(data[:len(data) // 2])
    result = export(output)
    assert [f['name'] for f in result['failed']] == ['a.jpg']
    assert files(result['folder']) == ['001_raw.jpg', '002_b.jpg']


@pytest.mark.parametrize('profile', ['whatsapp-hd', 'originals'])
@pytest.mark.parametrize('fits', [0, 2])
def test_a_full_disk(folder, output, export, monkeypatch, one_at_a_time, profile, fits):
    """The disk fills up halfway through a photo."""
    written = []

    def until_full(write):
        def wrapper(*args):
            written.append(args)
            if len(written) <= fits:
                return write(*args)
            dest = args[1] if profile == 'originals' else args[0]
            with open(dest, 'wb') as f:
                f.write(b'half a pho')
            raise OSError(errno.ENOSPC, 'No space left on device')
        return wrapper
    if profile == 'originals':
        monkeypatch.setattr(export_module.shutil, 'copyfile', until_full(export_module.shutil.copyfile))
    else:
        monkeypatch.setattr(Path, 'write_bytes', until_full(Path.write_bytes))
    result = export(output, profile)
    assert (result['exported'], len(result['failed'])) == (fits, 3 - fits)
    assert {f['reason'] for f in result['failed']} == {'No space left on device'}
    if fits:
        assert len(files(result['folder'])) == fits
    else:
        assert result['folder'] is None and files(output) == []


@pytest.mark.parametrize('profile', ['whatsapp-hd', 'originals'])
def test_a_photo_that_was_not_written_correctly_is_removed(folder, output, export, monkeypatch, profile):
    if profile == 'originals':
        monkeypatch.setattr(export_module.shutil, 'copyfile',
                            lambda src, dst: Path(dst).write_bytes(b'something else'))
    else:
        write = Path.write_bytes
        monkeypatch.setattr(Path, 'write_bytes', lambda path, data: write(path, data[:-5000]))
    result = export(output, profile)
    assert (result['exported'], len(result['failed'])) == (0, 3)
    assert files(output) == []


@pytest.mark.parametrize('profile', ['whatsapp-hd', 'originals'])
def test_an_output_folder_that_disappears(folder, output, export, monkeypatch,
                                          one_at_a_time, profile):
    """For example a USB stick that is unplugged after the first photo."""
    name = '_write_copy' if profile == 'originals' else '_write_jpeg'
    write, seen = getattr(export_module, name), []

    def unplug_before_the_second(*args):
        seen.append(args)
        if len(seen) == 2:
            shutil.rmtree(output)
        return write(*args)
    monkeypatch.setattr(export_module, name, unplug_before_the_second)
    before = snapshot(folder)
    result = export(output, profile)
    assert (result['folder'], result['exported'], len(seen)) == (None, 1, 2)
    reason = 'the export folder is no longer there'
    assert result['failed'] == [{'name': n, 'reason': reason} for n in ('b.heic', 'a.jpg')]
    assert snapshot(folder) == before


def test_notes_name_the_photo(folder, output, export):
    scene(1).save(folder / 'a.jpg', icc_profile=b'not a profile')
    (note,) = export(output)['notes']
    assert note['name'] == 'a.jpg' and 'colour profile' in note['note']


# ----------------------------------------------------------- several photos at once

@pytest.fixture
def many(tmp_path):
    """Sixteen photos in several formats. Two can't be read, two have something to note."""
    folder = tmp_path / 'many'
    names = [f'{i:02d}{ext}' for i, ext in enumerate(('.jpg', '.png', '.heic', '.tif') * 4)]
    paths = [save(folder / name, scene(i, (400, 300))) for i, name in enumerate(names)]
    for i in (3, 9):
        paths[i].write_bytes(b'not a photo')
    for i in (4, 8):
        scene(i, (400, 300)).save(paths[i], icc_profile=b'not a profile')
    return paths


@pytest.mark.parametrize('profile', ['whatsapp-hd', 'originals'])
def test_several_at_once_give_the_same(many, tmp_path, profile):
    results, exported = [], []
    for count in (1, 8):
        (output := tmp_path / f'{count}').mkdir()
        result = export_photos(many, many[0].parent, output, PROFILES[profile], at_once=count)
        exported.append({p.name: p.read_bytes() for p in Path(result.folder).iterdir()})
        result.folder = None
        results.append(result)
    assert results[0] == results[1] and exported[0] == exported[1]
    assert not results[0].stopped and results[0].total == 16
    if profile == 'whatsapp-hd':
        assert [f['name'] for f in results[1].failed] == [many[3].name, many[9].name]
        assert [n['name'] for n in results[1].notes] == [many[4].name, many[8].name]


@pytest.mark.parametrize('profile, expected', [('whatsapp-hd', 4), ('originals', 1)])
def test_how_many_are_exported_at_once(many, output, monkeypatch, profile, expected):
    """As many as are measured at once. Copies one by one, because the disk limits those."""
    monkeypatch.setattr(workers, 'photos_at_once', lambda: 4)
    lock, together, running, highest, shown = (
        threading.Lock(), threading.Barrier(expected), set(), [], [])

    def write(source, dest, *_):
        with lock:
            running.add(source)
            highest.append(len(running))
        together.wait(30)            # until as many others are in progress
        dest.write_bytes(b'photo')
        with lock:
            running.remove(source)
        return []
    monkeypatch.setattr(export_module, '_write_copy', write)
    monkeypatch.setattr(export_module, '_write_jpeg', write)
    result = export_photos(many, many[0].parent, output, PROFILES[profile],
                           lambda *progress: shown.append(progress))
    assert result.exported == 16 and max(highest) == expected
    assert shown == [(i, 16, p.name) for i, p in enumerate(many)]


def test_photos_in_progress_count_when_stopped(many, output, monkeypatch):
    stop, together, write = threading.Event(), threading.Barrier(4), export_module._write_copy

    def wrapper(source, dest):
        together.wait(30)            # four are in progress when the user stops it
        stop.set()
        return write(source, dest)
    monkeypatch.setattr(export_module, '_write_copy', wrapper)
    result = export_photos(many, many[0].parent, output, PROFILES['originals'],
                           should_stop=stop.is_set, at_once=4)
    assert (result.exported, result.stopped, result.failed) == (4, True, [])
    assert files(result.folder) == [f'{i:03d}_{p.name}' for i, p in enumerate(many[:4], 1)]


def test_the_folder_disappears_while_several_are_in_progress(many, output, monkeypatch):
    together, write = threading.Barrier(4, lambda: shutil.rmtree(output)), export_module._write_copy
    seen = []

    def wrapper(source, dest):
        seen.append(source)
        together.wait(30)
        return write(source, dest)
    monkeypatch.setattr(export_module, '_write_copy', wrapper)
    result = export_photos(many, many[0].parent, output, PROFILES['originals'], at_once=4)
    assert (result.folder, result.exported, result.stopped, len(seen)) == (None, 0, False, 4)
    assert [f['name'] for f in result.failed] == [p.name for p in many]
    assert {f['reason'] for f in result.failed} == {'the export folder is no longer there'}


# ------------------------------------------------------------------ over the server

@pytest.fixture
def paused(monkeypatch, one_at_a_time, in_worker):
    """Exports wait before their second photo until `paused.set()`."""
    go, waiting, seen = threading.Event(), threading.Event(), []
    write = export_module._write_jpeg

    @in_worker
    def wrapper(*args):
        seen.append(args)
        if len(seen) == 2:
            waiting.set()
            assert go.wait(30)
        return write(*args)
    monkeypatch.setattr(export_module, '_write_jpeg', wrapper)
    go.reached = lambda: waiting.wait(30)
    yield go
    go.set()


@pytest.mark.parametrize('change, reason', [
    ({'profile': 'poster'}, 'Unknown export profile'), ({'profile': None}, 'Unknown export profile'),
    ({'output': '{folder}'}, 'never writes there'), ({'output': '{folder}/missing'}, 'does not exist'),
    *(({'topn': value}, 'TOP N must be a whole number from 1 to 500')
      for value in (0, 501, 100000, 2.9, True, '3', 'all', None))])
def test_a_wrong_request_writes_nothing(folder, output, client, app, change, reason):
    request = {'profile': 'whatsapp-hd', 'output': str(output), 'topn': 2, **change}
    if request['output']:
        request['output'] = request['output'].format(folder=folder)
    before = snapshot(folder.parent)
    response = client.post('/api/export', json=request)
    assert response.status_code == 400 and reason in response.json['error']
    assert response.json.get('missing', False) == (reason == 'does not exist')
    assert app.state['export']['status'] == 'Idle'
    assert snapshot(folder.parent) == before


def test_the_number_of_exported_photos(folder, export, output, client, app):
    """An export without one uses what the app holds, and one that names it doesn't change that."""
    client.post('/api/weights', json={'topn': 2})
    request = {'profile': 'originals', 'output': str(output)}
    assert client.post('/api/export', json=request).json == {'ok': True}
    assert wait_for_export(client)['exported'] == 2
    assert export(output, topn=500)['exported'] == 3
    assert app.state['settings'].top == 2


def test_export_before_ranking(output, client, app, tmp_path):
    request = {'profile': 'whatsapp-hd', 'output': str(output)}
    assert client.post('/api/export', json=request).status_code == 400
    app.state['rank']['src_folder'] = str(tmp_path)       # ranked, but nothing in it
    assert client.post('/api/export', json=request).status_code == 400
    assert files(output) == []


def test_an_export_folder_that_cannot_be_made(folder, output, client, app, monkeypatch):
    def refuse(*args):
        raise PermissionError(errno.EACCES, 'Permission denied')
    monkeypatch.setattr(export_module, '_new_folder', refuse)
    app.state['export']['cancel'] = False
    steps.run_export([str(folder / 'a.jpg')], str(folder), str(output), PROFILES['whatsapp-hd'], {})
    progress = client.get('/api/progress/export').json
    assert (progress['status'], progress['running']) == ('Error: Permission denied', False)


def test_one_export_at_a_time(folder, output, export, client, paused):
    def second():
        assert paused.reached()
        response = client.post('/api/export', json={
            'profile': 'originals', 'output': str(output), 'topn': 1})
        assert response.status_code == 409 and 'already running' in response.json['error']
        progress = client.get('/api/progress/export').json
        assert progress['running'] and progress['status'] == 'Exporting b.heic (2/3)'
        assert progress['progress'] == 33
        paused.set()
    assert export(output, during=second)['exported'] == 3
    assert files(output) == ['Christmas - WhatsApp HD']
    assert export(output, 'originals')['exported'] == 3       # and then another


def test_stopping(folder, output, export, client, paused):
    def stop():
        assert paused.reached()
        assert client.post('/api/stop/export').status_code == 200
        paused.set()
    result = export(output, during=stop)
    assert result['stopped'] and (result['exported'], result['total']) == (2, 3)
    assert files(result['folder']) == ['001_raw.jpg', '002_b.jpg']
    status = client.get('/api/progress/export').json['status']
    assert status == 'Stopped · exported 2 of 3 photos'


def test_changes_during_an_export_do_not_affect_it(folder, output, export, client,
                                                   rank, paused, monkeypatch):
    other = folder.with_name('other')
    save(other / 'x.jpg', scene(5))
    monkeypatch.setattr(system, 'native_folder_dialog', lambda prompt: str(other))

    def change():
        assert paused.reached()
        client.post('/api/weights', json={'weights': {'sharpness': 1}, 'topn': 1})
        client.post('/api/decision', json={'path': str(folder / 'a.jpg'), 'choice': 'removed'})
        client.post('/api/browse')
        rank(other)
        paused.set()
    result = export(output, during=change)
    assert result['folder'] == str(output / 'Christmas - WhatsApp HD')
    assert files(result['folder']) == ['001_raw.jpg', '002_b.jpg', '003_a.jpg']


def test_exports_use_the_ranked_folder(folder, output, export, client, monkeypatch):
    other = folder.with_name('other')
    other.mkdir()
    monkeypatch.setattr(system, 'native_folder_dialog', lambda prompt: str(other))
    client.post('/api/browse')
    assert 'Christmas' in export(output, topn=1)['folder']
    # The check does too: exporting into the ranked folder is what's refused.
    response = client.post('/api/export', json={'profile': 'originals', 'output': str(folder)})
    assert response.status_code == 400


def test_browsing_for_an_output_folder(folder, output, client, app, monkeypatch):
    app.state['folder'] = str(folder)
    asked = []
    monkeypatch.setattr(system, 'native_folder_dialog',
                        lambda prompt, **options: asked.append(options) or str(output))
    assert client.post('/api/browse-output').json == {'folder': str(output)}
    assert asked == [{'allow_new': True}]
    assert app.state['folder'] == str(folder) and system.load_recents() == []


def test_phone_backgrounds_are_gone(folder, client):
    before = snapshot(folder)
    for route in ('/api/toggle-phonebg', '/api/export-phonebg'):
        assert client.post(route, json={'path': str(folder / 'a.jpg')}).status_code == 404
    assert snapshot(folder) == before
    page = whole_page(client).lower()
    assert not any(word in page for word in ('phone bg', 'phonebg', 'pbg', 'wallpaper'))


# --------------------------------------------------------------------- accepted crops

def accepted(boxes, folder):
    with open_store() as store:
        photos = {p.name: p for p in store.photos(folder, list_images(folder))}
    return to_apply(photos, boxes)


def test_only_accepted_crops_are_applied(folder, output):
    paths, box = [folder / 'a.jpg', folder / 'b.heic'], (0.25, 0.0, 0.5, 1.0)
    crops = accepted({'a.jpg': box, 'raw.rw2': box}, folder)
    result = export_photos(paths, folder, output, PROFILES['whatsapp-hd'], crops=crops)
    sizes = [Image.open(p).size for p in sorted(Path(result.folder).iterdir())]
    assert sizes == [(400, 600), (800, 600)] and result.notes == []


def test_original_files_are_never_cropped(folder, output):
    before = snapshot(folder)
    result = export_photos([folder / 'a.jpg', folder / 'b.heic'], folder, output,
                           PROFILES['originals'], crops=accepted({'a.jpg': (0, 0, 0.5, 0.5)}, folder))
    (copy, _) = sorted(Path(result.folder).iterdir())
    assert copy.read_bytes() == (folder / 'a.jpg').read_bytes() and snapshot(folder) == before
    assert result.notes == [{'name': 'a.jpg', 'note': export_module.NOTE_NOT_CROPPED}]


@pytest.mark.parametrize('when', ['before', 'during'])
def test_a_photo_that_was_changed_since_its_crop(folder, output, when):
    crops = accepted({'a.jpg': (0, 0, 0.5, 0.5)}, folder)

    def edit(*progress):
        save(folder / 'a.jpg', Image.new('RGB', (800, 600), 'blue'))
    if when == 'before':
        edit()
    result = export_photos([folder / 'a.jpg'], folder, output, PROFILES['whatsapp-hd'],
                           edit if when == 'during' else lambda *progress: None, crops=crops)
    assert Image.open(next(Path(result.folder).iterdir())).size == (800, 600)
    assert result.notes == [{'name': 'a.jpg', 'note': export_module.NOTE_CHANGED}]


def test_crops_that_change_during_an_export(folder, output):
    crops = accepted({'a.jpg': (0, 0, 0.5, 1)}, folder)

    def change(done, total, name):
        crops.clear()
        crops.update(accepted({'b.heic': (0, 0, 0.5, 1)}, folder))
    result = export_photos([folder / 'a.jpg', folder / 'b.heic'], folder, output,
                           PROFILES['whatsapp-hd'], change, crops=crops)
    sizes = [Image.open(p).size for p in sorted(Path(result.folder).iterdir())]
    assert sizes == [(400, 600), (800, 600)]
