"""The photo folder is only ever read: no step, failure or mistaken click may
change anything in it."""

import pytest
from helpers import OLD_SIG_CACHE, blurred, raw_photo, save, scene, snapshot

from curator import images
from curator.ranking import AdvancedPhotoAnalyzer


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


@pytest.mark.parametrize('step, reader', [
    ('cull', 'imread_bgr'), ('dedup', 'imread_gray'), ('rank', None)])
def test_a_stopped_run(folder, request, app, monkeypatch, step, reader):
    owner, name = (images, reader) if reader else (AdvancedPhotoAnalyzer, 'analyze_image')
    read = getattr(owner, name)

    def stop_then_read(*args):
        app.state[step]['cancel'] = True
        return read(*args)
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


# ---------------------------------------------------- a folder with the app's files

@pytest.fixture
def home(folder, app, monkeypatch):
    """A home folder with the app's settings in it, and photos in a subfolder."""
    home = folder.parent
    monkeypatch.setattr(app, 'RECENTS_FILE', home / '.photo_curator_recents.json')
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


def test_a_folder_with_the_cache_is_refused(app, folder, tmp_path):
    assert app.folder_problem(str(app.THUMB_DIR))
    assert app.folder_problem(str(app.THUMB_DIR.parent))
    link = tmp_path / 'link'
    try:
        link.symlink_to(app.THUMB_DIR.parent)
    except OSError:
        pass          # this system does not allow creating symlinks
    else:
        assert app.folder_problem(str(link))
    assert app.folder_problem(str(folder)) is None


def test_browsing_to_a_refused_folder_says_why(home, folder, client, app, monkeypatch):
    monkeypatch.setattr(app, 'native_folder_dialog', lambda prompt: str(home))
    result = client.post('/api/browse').json
    assert result['folder'] is None and 'more specific folder' in result['error']
    assert app.state['folder'] is None and app.load_recents() == []
    monkeypatch.setattr(app, 'native_folder_dialog', lambda prompt: str(folder))
    assert client.post('/api/browse').json == {'folder': str(folder)}
