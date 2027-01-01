"""The photo folder is only ever read: no step, failure or mistaken click may
change anything in it."""

import json
import subprocess
import sys
from pathlib import Path

import pytest
from fake_faces import BodyModel, a_face
from helpers import OLD_SIG_CACHE, blurred, raw_photo, save, scene, snapshot
from step_helpers import run_here

from curator import cli, export as exporting, faces, images, paths
from curator.folders import folder_problem
from curator.ranking import AdvancedPhotoAnalyzer
from web import steps, system


@pytest.fixture
def folder(tmp_path):
    """Two sharp photos, a duplicate, a blurry one, a phone photo and a RAW."""
    folder = tmp_path / 'photos'
    for name, img in (('1.jpg', scene(1)), ('2.jpg', scene(2)), ('2copy.jpg', scene(2)),
                      ('blurry.jpg', blurred(scene(9))), ('phone.heic', scene(3))):
        save(folder / name, img)
    raw_photo(folder / 'camera.rw2')
    return folder


@pytest.fixture
def output(tmp_path):
    (tmp_path / 'exports').mkdir()
    return tmp_path / 'exports'


def test_the_full_pipeline_changes_nothing(folder, output, cull, dedup, rank, export):
    before = snapshot(folder)
    assert cull(folder)['blurry.jpg'] == 'blurry'
    assert len(dedup(folder)) == 4       # so there was a duplicate
    assert len(rank(folder)) == 4
    for profile in ('whatsapp-hd', 'originals'):
        assert export(output, profile)['exported'] == 4
    assert snapshot(folder) == before


def test_a_folder_without_write_permission(folder, output, cull, dedup, rank, export):
    expected = cull(folder), dedup(folder), rank(folder)
    folder.chmod(0o555)
    try:
        before = snapshot(folder)
        assert (cull(folder), dedup(folder), rank(folder)) == expected
        for profile in ('whatsapp-hd', 'originals'):
            assert export(output, profile)['exported'] == 4
        assert snapshot(folder) == before
    finally:
        folder.chmod(0o755)       # so that pytest can clean up


def test_people_changes_nothing_and_exports_no_faces(folder, output, cull, dedup, rank, export,
                                                     people, client, app):
    """Every photo gets a face, so there is face data for each of them."""
    before = snapshot(folder)
    face = a_face('someone')
    assert set(people(folder, lambda bgr: [face]).values()) == {1}
    (person,) = client.get('/api/people').json['people']
    assert len(person) == 6 and client.get(person[0]['thumb']).status_code == 200
    cull(folder), dedup(folder), rank(folder)
    results = [export(output, profile) for profile in ('whatsapp-hd', 'originals')]
    assert snapshot(folder) == before
    exported = [p for p in output.rglob('*') if p.is_file()]
    assert len(exported) == 8
    vector = faces._to_saved(face)['vector'].encode()
    content = b''.join(p.read_bytes() for p in exported) + json.dumps(results).encode()
    assert vector[:24] not in content and face.vector[:6].tobytes() not in content
    assert b'face' not in json.dumps(results).encode()
    for original in output.glob('*Original*/*'):
        assert original.read_bytes() == (folder / original.name.split('_', 1)[1]).read_bytes()


def test_people_coverage_changes_nothing_and_exports_no_faces(folder, output, cull, dedup, rank,
                                                              export, client, app, model,
                                                              monkeypatch, one_at_a_time):
    """Every photo has a face, and two photos are the same file. The first run is
    stopped while it looks for faces."""
    before = snapshot(folder)
    face, seen = a_face('someone', (0.1, 0.1, 0.8, 0.8)), []

    def find(bgr):
        seen.append(bgr)
        app.state['rank']['cancel'] = len(seen) == 2
        return [face]
    cull(folder), dedup(folder)
    steps._put_options({'people_coverage': True})
    for expected, applied in (('Stopped', False), ('Done', True)):
        rank(folder, model=find)
        page = client.get('/api/progress/rank').json
        assert page['status'].startswith(expected) and page['coverage']['applied'] == applied
        results = [export(output, profile) for profile in ('whatsapp-hd', 'originals')]
        assert snapshot(folder) == before
    assert len(seen) == 5 and page['coverage']['people'] == 1

    exported = [p for p in output.rglob('*') if p.is_file()]
    assert len(exported) == 16
    vector = faces._to_saved(face)['vector'].encode()
    content = b''.join(p.read_bytes() for p in exported) + json.dumps(results).encode()
    assert vector[:24] not in content and face.vector[:6].tobytes() not in content
    assert b'face' not in json.dumps(results).encode()


def test_ignoring_people_changes_nothing_and_exports_no_faces(folder, output, cull, dedup, rank,
                                                              export, client, app, model):
    """Two people are in every photo, and one of them is ignored."""
    before = snapshot(folder)
    those = [a_face('someone', (0.1, 0.1, 0.3, 0.8)), a_face('stranger', (0.6, 0.1, 0.3, 0.8))]
    cull(folder), dedup(folder)
    steps._put_options({'people_coverage': True})
    run_here('people', folder, app.state['settings'], faces.CURRENT, lambda bgr: those)
    ignored = client.get('/api/people').json['people'][1]
    assert client.post('/api/people/ignore', json={
        'faces': [{'path': f['path'], 'number': f['number']} for f in ignored],
        'ignored': True}).json == {'ok': True}
    rank(folder, model=lambda bgr: those)
    page = client.get('/api/progress/rank').json['coverage']
    assert (page['people'], len(page['ignored'])) == (1, 1)
    results = [export(output, profile) for profile in ('whatsapp-hd', 'originals')]
    assert snapshot(folder) == before

    exported = [p for p in output.rglob('*') if p.is_file()]
    assert len(exported) == 8
    content = b''.join(p.read_bytes() for p in exported) + json.dumps(results).encode()
    for face in those:
        assert faces._to_saved(face)['vector'].encode()[:24] not in content
        assert face.vector[:6].tobytes() not in content
    assert not any(word in json.dumps(results) for word in ('face', 'ignore'))
    for original in output.glob('*Original*/*'):
        assert original.read_bytes() == (folder / original.name.split('_', 1)[1]).read_bytes()


def test_crops_change_nothing_and_do_not_say_where_people_are(folder, output, cull, dedup, rank,
                                                              finish, export, client,
                                                              body_model):
    """There is someone far away in every photo, and one of the suggestions is accepted."""
    before = snapshot(folder)
    face, body = a_face('someone', (0.4567, 0.2, 0.04, 0.06), 180), (0.4321, 0.18, 0.08, 0.5)
    cull(folder), dedup(folder)
    steps._put_options({'suggest_crops': True})
    rank(folder), finish(lambda bgr: [face], BodyModel(boxes=[body]))
    photos = client.get('/api/progress/finish').json['photos']
    assert len(photos) == 4 and all(p['crops'] for p in photos)
    for crop in photos[0]['crops']:
        assert client.get(crop['image']).status_code == 200
    page = client.post('/api/crop', json={'path': photos[0]['path'], 'kind': 'same'}).json
    assert [p['cropped'] for p in page['photos']] == [True, False, False, False]
    results = [export(output, profile) for profile in ('whatsapp-hd', 'originals')]
    assert snapshot(folder) == before

    exported = [p for p in output.rglob('*') if p.is_file()]
    assert len(exported) == 8
    whole = [images.open_image_pil(p['path']).size for p in photos]
    jpegs = [images.open_image_pil(p).size for p in sorted(output.glob('*WhatsApp*/*'))]
    assert jpegs[1:] == whole[1:] and max(jpegs[0]) < max(whole[0])
    for original in output.glob('*Original*/*'):
        assert original.read_bytes() == (folder / original.name.split('_', 1)[1]).read_bytes()
    said = json.dumps(results)
    content = b''.join(p.read_bytes() for p in exported) + said.encode()
    assert faces._to_saved(face)['vector'].encode()[:24] not in content
    assert not any(word in said for word in ('box', 'bod', 'face'))
    assert not any(number in json.dumps([page, results]) for number in ('0.4567', '0.4321'))


def test_brighter_versions_change_nothing_and_do_not_say_how_light_faces_are(
        folder, output, cull, dedup, rank, finish, export, client, app, model, monkeypatch):
    """Every photo gets a suggestion, and one of them is accepted."""
    before = snapshot(folder)
    face = a_face('someone', (0.4567, 0.2, 0.1, 0.1), 180)
    monkeypatch.setattr(faces, 'lightness', lambda values, those: {
        'faces': [17.2931], 'rest': 46.8375})
    cull(folder), dedup(folder)
    steps._put_options({'suggest_brighter': True})
    rank(folder), finish(lambda bgr: [face])
    photos = client.get('/api/progress/finish').json['photos']
    assert len(photos) == 4 and all(p['brighter'] for p in photos)
    versions = [v['image'] for v in photos[0]['brighter']['versions']]
    for url in (photos[0]['brighter']['before'], *versions):
        assert client.get(url).status_code == 200
    page = client.post('/api/brighter', json={'path': photos[0]['path'], 'kind': 'full'}).json
    assert [p['brighter']['accepted'] for p in page['photos']] == [True, False, False, False]
    results = [export(output, profile) for profile in ('whatsapp-hd', 'originals')]
    assert snapshot(folder) == before

    exported = [p for p in output.rglob('*') if p.is_file()]
    assert len(exported) == 8
    for original in output.glob('*Original*/*'):
        assert original.read_bytes() == (folder / original.name.split('_', 1)[1]).read_bytes()
    said = json.dumps([page, results]) + app.state['finish']['status']
    content = b''.join(p.read_bytes() for p in exported) + said.encode()
    how = app.state['rank']['brighter'][photos[0]['name']]
    for number in (17.2931, 46.8375, 0.4567, how.dark, how.light):
        assert str(number)[:7].encode() not in content
    assert not any(word in said for word in ('stops', 'lightness'))
    assert 'face' not in json.dumps(results)


@pytest.mark.parametrize('step, reader', [
    ('cull', 'imread_bgr'), ('dedup', 'imread_gray'), ('rank', None), ('people', 'imread_bgr')])
def test_a_stopped_run(folder, request, app, monkeypatch, step, reader):
    owner, name = (images, reader) if reader else (AdvancedPhotoAnalyzer, 'analyze_image')
    read = getattr(owner, name)

    def stop_then_read(*args, **options):
        app.state[step]['cancel'] = True
        return read(*args, **options)
    monkeypatch.setattr(owner, name, stop_then_read)
    before = snapshot(folder)
    request.getfixturevalue(step)(folder)
    assert app.state[step]['status'].startswith('Stopped')
    assert snapshot(folder) == before


def test_a_stopped_export(folder, output, rank, export, client):
    rank(folder)
    before = snapshot(folder)
    result = export(output, during=lambda: client.post('/api/stop/export'))
    assert result['stopped'] and result['exported'] < 6
    assert snapshot(folder) == before


def test_an_unreadable_photo(folder, output, cull, dedup, rank, export):
    (folder / 'broken.jpg').write_bytes(b'not a photo')
    (folder / 'broken.cr2').write_bytes(b'not a photo')
    before = snapshot(folder)
    rank(folder)          # each on the whole folder, then on what the last one kept
    dedup(folder)
    cull(folder)
    dedup(folder)
    rank(folder)
    assert snapshot(folder) == before
    (folder / '1.jpg').write_bytes(b'damaged since it was ranked')
    before = snapshot(folder)
    for profile in ('whatsapp-hd', 'originals'):
        assert export(output, profile)['exported'] >= 3
    assert snapshot(folder) == before


def test_what_earlier_versions_left_stays(folder, output, cull, dedup, rank, export):
    for name in ('Blurred', 'Duplicates', 'TOP_50', 'PhoneBG/Original'):
        save(folder / name / '001_1.jpg', scene(1))
    (folder / OLD_SIG_CACHE).write_text('{"from an earlier version": "00"}')
    before = snapshot(folder)
    cull(folder)
    dedup(folder)
    assert len(rank(folder)) == 4
    assert export(output)['exported'] == 4
    assert snapshot(folder) == before


# ---------------------------------------------------------------- the command line

@pytest.mark.parametrize('profile', ['whatsapp-hd', 'originals'])
def test_the_command_line(folder, output, profile):
    """In a process of its own, as users run it."""
    before = snapshot(folder)
    result = subprocess.run(
        [sys.executable, '-m', 'curator', 'run', str(folder), '--output', str(output),
         '--profile', profile], cwd=Path(cli.__file__).parent.parent, capture_output=True)
    assert result.returncode == 0 and len(list(output.glob('*/*'))) == 4
    assert snapshot(folder) == before


@pytest.mark.parametrize('module, reader', [
    (images, 'imread_bgr'), (images, 'imread_gray'), (exporting, '_write_jpeg')])
def test_an_interrupted_command(folder, output, monkeypatch, module, reader):
    read = getattr(module, reader)

    def interrupt_then_read(*args):
        interrupts[0].asked = True
        return read(*args)
    interrupts, create = [], cli._Interrupt
    monkeypatch.setattr(cli, '_Interrupt', lambda: interrupts.append(create()) or interrupts[0])
    monkeypatch.setattr(module, reader, interrupt_then_read)
    before = snapshot(folder)
    assert cli.main(['run', str(folder), '--output', str(output)]) == 130
    assert snapshot(folder) == before


@pytest.mark.parametrize('stop', [False, True])
def test_a_command_with_people_coverage(folder, output, monkeypatch, model, stop):
    interrupts, create = [], cli._Interrupt
    monkeypatch.setattr(cli, '_Interrupt', lambda: interrupts.append(create()) or interrupts[0])

    def find(bgr):
        interrupts[0].asked = stop
        return [a_face('someone', (0.1, 0.1, 0.8, 0.8))]
    monkeypatch.setattr(cli.models, 'load', lambda entry: find)
    before = snapshot(folder)
    code = cli.main(['run', str(folder), '--output', str(output), '--people-coverage'])
    assert code == (130 if stop else 0) and len(list(output.glob('*/*'))) == (0 if stop else 4)
    assert snapshot(folder) == before


@pytest.mark.parametrize('stop', [False, True])
def test_a_command_with_crops(folder, output, monkeypatch, capsys, body_model, stop):
    interrupts, create = [], cli._Interrupt
    monkeypatch.setattr(cli, '_Interrupt', lambda: interrupts.append(create()) or interrupts[0])

    def find_bodies(bgr):
        interrupts[0].asked = stop
        return [(0.4321, 0.18, 0.08, 0.5)]
    face = a_face('someone', (0.4567, 0.2, 0.04, 0.06), 180)
    monkeypatch.setattr(cli.models, 'load', lambda entry: (
        (lambda bgr: [face]) if entry is faces.CURRENT else find_bodies))
    before = snapshot(folder)
    code = cli.main(['run', str(folder), '--output', str(output), '--suggest-crops', '--json'])
    out = capsys.readouterr().out
    assert code == (130 if stop else 0) and len(list(output.glob('*/*'))) == (0 if stop else 4)
    assert snapshot(folder) == before and '4567' not in out and '4321' not in out


@pytest.mark.parametrize('stop', [False, True])
def test_a_command_with_brighter_versions(folder, output, monkeypatch, capsys, model, stop):
    interrupts, create, read = [], cli._Interrupt, faces.upright_in_srgb
    monkeypatch.setattr(cli, '_Interrupt', lambda: interrupts.append(create()) or interrupts[0])

    def measure(path, *how):
        interrupts[0].asked = stop
        return read(path, *how)
    monkeypatch.setattr(faces, 'upright_in_srgb', measure)
    monkeypatch.setattr(faces, 'lightness', lambda values, those: {
        'faces': [17.2931], 'rest': 46.8375})
    face = a_face('someone', (0.4567, 0.2, 0.1, 0.1), 180)
    monkeypatch.setattr(cli.models, 'load', lambda entry: lambda bgr: [face])
    before = snapshot(folder)
    code = cli.main(['run', str(folder), '--output', str(output), '--suggest-brighter', '--json'])
    out = capsys.readouterr().out
    assert code == (130 if stop else 0) and len(list(output.glob('*/*'))) == (0 if stop else 4)
    assert snapshot(folder) == before and ('"brighter": "suggested"' in out) != stop
    assert not any(number in out for number in ('4567', '17.29', '46.83'))


def test_a_failed_command(folder, output, monkeypatch):
    def fail(*args):
        raise OSError(28, 'No space left on device')
    monkeypatch.setattr(exporting, '_write_jpeg', fail)
    (folder / 'broken.jpg').write_bytes(b'not a photo')
    before = snapshot(folder)
    assert cli.main(['run', str(folder), '--output', str(output)]) == 1
    assert cli.main(['run', str(folder), '--output', str(folder)]) == 2
    assert snapshot(folder) == before


# ---------------------------------------------------- a folder with the app's files

@pytest.fixture
def home(folder, app, monkeypatch):
    """A home folder with the app's settings in it, and photos in a subfolder."""
    home = folder.parent
    monkeypatch.setattr(paths, 'recents_file', lambda: home / '.photo_curator_recents.json')
    save(home / 'loose.jpg', scene(4))
    return home


@pytest.mark.parametrize('step', ['cull', 'dedup', 'rank'])
def test_a_folder_with_the_apps_settings_is_refused(home, client, app, step):
    before = snapshot(home)
    response = client.post(f'/api/run/{step}', json={'folder': str(home)})
    assert response.status_code == 400
    assert 'choose a more specific folder' in response.json['error']
    assert app.state[step]['status'] == 'Idle'
    assert app.state['folder'] is None
    assert snapshot(home) == before


def test_a_folder_with_the_cache_is_refused(folder, tmp_path):
    assert folder_problem(str(paths.cache_folder()))
    assert folder_problem(str(paths.cache_folder().parent))
    link = tmp_path / 'link'
    try:
        link.symlink_to(paths.cache_folder().parent)
    except OSError:
        pass          # this system does not allow creating symlinks
    else:
        assert folder_problem(str(link))
    assert folder_problem(str(folder)) is None


def test_browsing_to_a_refused_folder_says_why(home, folder, client, app, monkeypatch):
    monkeypatch.setattr(system, 'native_folder_dialog', lambda prompt: str(home))
    result = client.post('/api/browse').json
    assert result['folder'] is None and 'more specific folder' in result['error']
    assert app.state['folder'] is None and system.load_recents() == []
    monkeypatch.setattr(system, 'native_folder_dialog', lambda prompt: str(folder))
    assert client.post('/api/browse').json == {'folder': str(folder)}
