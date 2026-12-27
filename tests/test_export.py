"""Exports copy untouched originals, in rank order, and delete nothing."""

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
    app.state['folder'] = str(tmp_path)
    app.state['rank']['scores'] = [PhotoScoreV3(name, str(path), **values[name])
                                   for name, path in paths.items()]
    return tmp_path


def export(client, topn):
    response = client.post('/api/export', json={'topn': topn})
    assert response.status_code == 200
    return response.json


def test_top_n_is_copied_in_rank_order(folder, client):
    before = snapshot(folder)
    assert export(client, 2) == {'ok': True, 'copied': 2, 'dest': str(folder / 'TOP_2')}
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
    export(client, 2)
    assert (folder / 'TOP_2' / 'my edit.jpg').read_bytes() == b'hours of work'
    assert len(list((folder / 'TOP_2').iterdir())) == 3


def test_a_photo_deleted_since_ranking_is_skipped(folder, client):
    (folder / 'raw.rw2').unlink()
    assert export(client, 3)['copied'] == 2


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
