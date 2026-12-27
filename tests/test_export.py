"""Exports copy untouched originals, in rank order. The only files they remove
are their own earlier copies, never ones the user added or edited."""

import os

import pytest
from helpers import raw_photo, save, scene, snapshot
from PIL import Image

from photo_ranking_v3 import PhotoScoreV3


@pytest.fixture
def folder(tmp_path, app):
    """Three ranked photos. Best first by default: raw.rw2, b.heic, a.jpg."""
    paths = {'a.jpg': save(tmp_path / 'a.jpg', scene(1)),
             'b.heic': save(tmp_path / 'b.heic', scene(2)),
             'raw.rw2': raw_photo(tmp_path / 'raw.rw2')}
    values = {'a.jpg': dict(sharpness=90, color=10),
              'b.heic': dict(sharpness=50, color=70),
              'raw.rw2': dict(sharpness=70, color=70, composition=50)}
    app.state['rank']['src_folder'] = str(tmp_path)
    app.state['rank']['scores'] = [PhotoScoreV3(name, str(path), **values[name])
                                   for name, path in paths.items()]
    return tmp_path


def export(client, topn):
    response = client.post('/api/export', json={'topn': topn})
    assert response.status_code == 200
    return response.json


def test_top_n_is_copied_in_rank_order(folder, client):
    before = snapshot(folder)
    assert export(client, 2) == {'ok': True, 'copied': 2, 'kept': 0,
                                 'dest': str(folder / 'TOP_2')}
    assert snapshot(folder) == {**before, 'TOP_2/001_raw.rw2': before['raw.rw2'],
                                'TOP_2/002_b.heic': before['b.heic']}


def test_asking_for_more_than_there_is(folder, client):
    assert export(client, 50)['copied'] == 3
    assert sorted(p.name for p in (folder / 'TOP_50').iterdir()) == [
        '001_raw.rw2', '002_b.heic', '003_a.jpg']


def test_weights_change_the_order(folder, client):
    only_sharpness = dict.fromkeys(('aesthetic', 'composition', 'technical', 'color'), 0)
    ranked = client.post('/api/weights', json={
        'weights': {**only_sharpness, 'sharpness': 1}, 'topn': 3}).json['photos']
    assert [p['name'] for p in ranked] == ['a.jpg', 'raw.rw2', 'b.heic']
    assert [p['score'] for p in ranked] == ['90.0', '70.0', '50.0']
    export(client, 1)
    assert [p.name for p in (folder / 'TOP_1').iterdir()] == ['001_a.jpg']


def test_removed_photos_are_skipped_until_restored(folder, client):
    before = snapshot(folder)
    result = client.post('/api/exclude', json={'path': str(folder / 'raw.rw2')}).json
    assert result['removed'] == 1
    assert [p['name'] for p in result['photos']] == ['b.heic', 'a.jpg']
    export(client, 2)
    assert sorted(p.name for p in (folder / 'TOP_2').iterdir()) == ['001_b.heic', '002_a.jpg']
    assert (folder / 'raw.rw2').read_bytes() == before['raw.rw2']

    result = client.post('/api/restore', json={'all': True}).json
    assert (result['removed'], len(result['photos'])) == (0, 3)


def test_files_already_in_the_export_folder_stay(folder, client):
    (folder / 'TOP_2').mkdir()
    (folder / 'TOP_2' / 'my edit.jpg').write_bytes(b'hours of work')
    assert export(client, 2)['kept'] == 1
    assert (folder / 'TOP_2' / 'my edit.jpg').read_bytes() == b'hours of work'
    assert len(list((folder / 'TOP_2').iterdir())) == 3


def exclude(client, path):
    assert client.post('/api/exclude', json={'path': str(path)}).status_code == 200


def test_exporting_again_replaces_the_earlier_copies(folder, client):
    before = snapshot(folder)
    export(client, 2)
    exclude(client, folder / 'raw.rw2')
    result = export(client, 2)
    assert (result['copied'], result['kept']) == (2, 0)
    assert snapshot(folder) == {**before, 'TOP_2/001_b.heic': before['b.heic'],
                                'TOP_2/002_a.jpg': before['a.jpg']}


def test_exporting_the_same_again_changes_nothing(folder, client):
    first = export(client, 2)
    after = snapshot(folder)
    assert export(client, 2) == first
    assert snapshot(folder) == after


@pytest.mark.parametrize('still_ranked', [True, False])
def test_an_edited_copy_is_kept(folder, client, still_ranked):
    export(client, 2)
    edited = folder / 'TOP_2' / '001_raw.rw2'
    stat, content = edited.stat(), bytearray(edited.read_bytes())
    content[-1] ^= 1            # a tag editor can keep both the size and the date
    edited.write_bytes(content)
    os.utime(edited, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    if not still_ranked:
        exclude(client, folder / 'raw.rw2')
    result = export(client, 2)
    assert (result['copied'], result['kept']) == ((1, 1) if still_ranked else (2, 1))
    assert edited.read_bytes() == content


@pytest.mark.parametrize('name', ['raw.rw2', '1_raw.rw2', '003_raw.rw2', '2024_raw.rw2'])
def test_a_copy_the_export_did_not_make_is_kept(folder, client, name):
    """Even an identical one: its name says it isn't from a TOP 2."""
    (folder / 'TOP_2').mkdir()
    raw_photo(folder / 'TOP_2' / name)
    assert export(client, 2)['kept'] == 1
    assert (folder / 'TOP_2' / name).exists()


def test_a_failed_copy_is_not_left_behind(folder, client, app, monkeypatch):
    """It would look like a file the user edited, and block the next export."""
    def disk_full(src, dst):
        with open(dst, 'wb') as f:
            f.write(b'half a pho')
        raise OSError('No space left on device')
    with monkeypatch.context() as m:
        m.setattr(app.shutil, 'copy2', disk_full)
        assert export(client, 2)['copied'] == 0
    assert (export(client, 2)['copied'], export(client, 2)['kept']) == (2, 0)


def test_the_last_copy_of_a_photo_is_kept(folder, client):
    export(client, 2)
    (folder / 'raw.rw2').unlink()
    exclude(client, folder / 'raw.rw2')
    assert export(client, 2)['kept'] == 1
    assert (folder / 'TOP_2' / '001_raw.rw2').exists()


def test_earlier_copies_of_a_since_moved_photo_are_replaced(folder, client):
    export(client, 2)
    (folder / 'Blurred').mkdir()
    (folder / 'raw.rw2').rename(folder / 'Blurred' / 'raw.rw2')
    exclude(client, folder / 'raw.rw2')
    assert export(client, 2)['kept'] == 0
    assert sorted(p.name for p in (folder / 'TOP_2').iterdir()) == ['001_b.heic', '002_a.jpg']


def test_a_photo_deleted_since_ranking_is_skipped(folder, client):
    (folder / 'raw.rw2').unlink()
    assert export(client, 3)['copied'] == 2


def test_exports_go_to_the_ranked_folder(tmp_path, rank, client, app, monkeypatch):
    ranked, other = tmp_path / 'ranked', tmp_path / 'other'
    save(ranked / 'a.jpg', scene(1))
    other.mkdir()
    rank(ranked)
    monkeypatch.setattr(app, 'native_folder_dialog', lambda prompt: str(other))
    client.post('/api/browse')
    assert export(client, 1)['dest'] == str(ranked / 'TOP_1')
    client.post('/api/toggle-phonebg', json={'path': str(ranked / 'a.jpg')})
    result = client.post('/api/export-phonebg', json={}).json
    assert (result['copied'], result['dest']) == (1, str(ranked / 'PhoneBG'))
    assert snapshot(other) == {}


def test_export_without_a_folder(client):
    assert client.post('/api/export', json={'topn': 5}).status_code == 400
    assert client.post('/api/export-phonebg', json={}).status_code == 400


def test_phone_wallpapers(folder, client):
    before = snapshot(folder)
    for name in ('a.jpg', 'b.heic', 'raw.rw2', 'b.heic'):      # b.heic: on, then off
        client.post('/api/toggle-phonebg', json={'path': str(folder / name)})
    result = client.post('/api/export-phonebg', json={}).json
    assert (result['copied'], result['cropped']) == (2, 2)

    after = snapshot(folder)
    assert set(after) - set(before) == {
        'PhoneBG/Original/001_raw.rw2', 'PhoneBG/Original/003_a.jpg',
        'PhoneBG/Wallpaper_19.5x9/001_raw.jpg', 'PhoneBG/Wallpaper_19.5x9/003_a.jpg'}
    assert after['PhoneBG/Original/001_raw.rw2'] == before['raw.rw2']
    assert after['PhoneBG/Original/003_a.jpg'] == before['a.jpg']
    assert {name: after[name] for name in before} == before
    with Image.open(folder / 'PhoneBG' / 'Wallpaper_19.5x9' / '001_raw.jpg') as img:
        assert (img.format, img.size) == ('JPEG', (1290, 2796))


def test_no_wallpapers_flagged(folder, client):
    before = snapshot(folder)
    assert client.post('/api/export-phonebg', json={}).json['copied'] == 0
    assert snapshot(folder) == before
