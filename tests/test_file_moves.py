"""Originals move only when asked, and are never lost or overwritten."""

import pytest
from helpers import blurred, save, scene, snapshot

from photo_file_organizer import free_path

SHARP = ('a.jpg', 'b.jpg', 'c.jpg')


@pytest.fixture
def folder(tmp_path):
    """Three sharp photos and a blurry one."""
    for seed, name in enumerate(SHARP):
        save(tmp_path / name, scene(seed))
    save(tmp_path / 'blurry.jpg', blurred(scene(9)))
    return tmp_path


def set_tier(client, path, tier):
    response = client.post('/api/toggle-status', json={'path': str(path), 'tier': tier})
    assert response.status_code == 200
    return response.json


def test_the_pipeline_moves_nothing_by_itself(folder, cull, dedup, rank):
    before = snapshot(folder)
    assert cull(folder)['blurry.jpg'] == 'blurry'
    save(folder / 'copy.jpg', scene(0))
    before['copy.jpg'] = (folder / 'copy.jpg').read_bytes()
    cull(folder)
    assert len(dedup(folder)) == 3      # so there was a duplicate to move
    rank(folder)
    assert snapshot(folder) == before


def test_move_blurry_moves_only_the_blurry_photos(folder, cull, client):
    before = snapshot(folder)
    cull(folder)
    result = client.post('/api/move-blurry').json
    assert result == {'ok': True, 'moved': 1, 'dest': str(folder / 'Blurred')}
    before['Blurred/blurry.jpg'] = before.pop('blurry.jpg')
    assert snapshot(folder) == before


def test_move_blurry_twice_is_harmless(folder, cull, client):
    cull(folder)
    client.post('/api/move-blurry')
    after = snapshot(folder)
    assert client.post('/api/move-blurry').json['moved'] == 0
    assert snapshot(folder) == after


def test_move_blurry_follows_a_manual_tier_change(folder, cull, client):
    cull(folder)
    set_tier(client, folder / 'blurry.jpg', 'soft')
    set_tier(client, folder / 'a.jpg', 'blurry')
    assert client.post('/api/move-blurry').json['moved'] == 1
    assert set(snapshot(folder)) == {'b.jpg', 'c.jpg', 'blurry.jpg', 'Blurred/a.jpg'}


def test_move_blurry_never_overwrites(folder, cull, client):
    (folder / 'Blurred').mkdir()
    (folder / 'Blurred' / 'blurry.jpg').write_bytes(b'from an earlier shoot')
    before = snapshot(folder)
    cull(folder)
    assert client.post('/api/move-blurry').json['moved'] == 1
    after = snapshot(folder)
    assert after['Blurred/blurry.jpg'] == b'from an earlier shoot'
    assert sorted(after.values()) == sorted(before.values())


@pytest.fixture
def browse_elsewhere(app, client, monkeypatch, tmp_path_factory):
    """Pick another folder with Browse, without starting a run."""
    def browse():
        other = tmp_path_factory.mktemp('other')
        monkeypatch.setattr(app, 'native_folder_dialog', lambda prompt: str(other))
        assert client.post('/api/browse').json == {'folder': str(other)}
        return other
    return browse


def test_move_blurry_uses_the_culled_folder(folder, cull, client, browse_elsewhere):
    cull(folder)
    other = browse_elsewhere()
    result = client.post('/api/move-blurry').json
    assert result == {'ok': True, 'moved': 1, 'dest': str(folder / 'Blurred')}
    assert (folder / 'Blurred' / 'blurry.jpg').exists()
    assert snapshot(other) == {}


def test_tier_changes_stay_in_the_culled_folder(folder, cull, client, browse_elsewhere):
    before = snapshot(folder)
    cull(folder)
    client.post('/api/move-blurry')
    other = browse_elsewhere()
    (other / 'Blurred').mkdir()
    moved = set_tier(client, folder / 'a.jpg', 'blurry')['path']
    assert moved == str(folder / 'Blurred' / 'a.jpg')
    set_tier(client, moved, 'sharp')
    set_tier(client, folder / 'blurry.jpg', 'soft')
    assert snapshot(folder) == before
    assert snapshot(other) == {}


def test_move_blurry_without_a_folder(client):
    assert client.post('/api/move-blurry').status_code == 400


def test_blurry_and_back_restores_the_same_file(folder, cull, client):
    before = snapshot(folder)
    cull(folder)
    client.post('/api/move-blurry')
    result = set_tier(client, folder / 'blurry.jpg', 'sharp')
    assert result['path'] == str(folder / 'blurry.jpg')
    assert snapshot(folder) == before


def test_unblurring_restores_the_right_photo_after_a_name_clash(folder, cull, client):
    (folder / 'Blurred').mkdir()
    (folder / 'Blurred' / 'blurry.jpg').write_bytes(b'from an earlier shoot')
    before = snapshot(folder)
    cull(folder)
    client.post('/api/move-blurry')
    # The page is told where the photo went...
    (photo,) = [p for p in client.get('/api/progress/cull').json['photos']
                if p['name'] == 'blurry.jpg']
    assert photo['path'] == str(folder / 'Blurred' / 'blurry_2.jpg')
    assert client.get(photo['thumb']).status_code == 200
    # ...and the photo gets its own name back.
    result = set_tier(client, photo['path'], 'soft')
    assert result['path'] == str(folder / 'blurry.jpg')
    assert snapshot(folder) == before


def test_unblurring_never_overwrites(folder, cull, client):
    cull(folder)
    client.post('/api/move-blurry')
    (folder / 'blurry.jpg').write_bytes(b'copied from the card again')
    before = snapshot(folder)
    result = set_tier(client, folder / 'Blurred' / 'blurry.jpg', 'soft')
    assert result['path'] == str(folder / 'blurry_2.jpg')
    after = snapshot(folder)
    assert after['blurry.jpg'] == b'copied from the card again'
    assert sorted(after.values()) == sorted(before.values())


def test_a_photo_moved_by_hand_is_not_swapped_for_another(folder, cull, client):
    cull(folder)
    (folder / 'Blurred').mkdir()
    (folder / 'Blurred' / 'blurry.jpg').write_bytes(b'from an earlier shoot')
    (folder / 'blurry.jpg').unlink()
    before = snapshot(folder)
    set_tier(client, folder / 'blurry.jpg', 'soft')
    assert snapshot(folder) == before


def test_name_clashes_get_the_first_free_number(tmp_path):
    assert free_path(tmp_path / 'a.jpg') == tmp_path / 'a.jpg'
    (tmp_path / 'a.jpg').touch()
    (tmp_path / 'a_2.jpg').touch()
    assert free_path(tmp_path / 'a.jpg') == tmp_path / 'a_3.jpg'


def test_marking_blurry_moves_the_file_once_blurred_exists(folder, cull, client):
    cull(folder)
    before = snapshot(folder)
    # Nothing has been moved yet, so this is only a mark.
    assert set_tier(client, folder / 'a.jpg', 'blurry')['path'] == str(folder / 'a.jpg')
    assert snapshot(folder) == before

    client.post('/api/move-blurry')
    moved = set_tier(client, folder / 'b.jpg', 'blurry')['path']
    assert moved == str(folder / 'Blurred' / 'b.jpg')
    assert not (folder / 'b.jpg').exists()
    restored = set_tier(client, moved, 'soft')['path']
    assert restored == str(folder / 'b.jpg')
    assert (folder / 'b.jpg').read_bytes() == before['b.jpg']


def test_marking_blurry_never_overwrites(folder, cull, client):
    (folder / 'Blurred').mkdir()
    (folder / 'Blurred' / 'a.jpg').write_bytes(b'from an earlier shoot')
    before = snapshot(folder)
    cull(folder)
    set_tier(client, folder / 'a.jpg', 'blurry')
    after = snapshot(folder)
    assert after['Blurred/a.jpg'] == b'from an earlier shoot'
    assert sorted(after.values()) == sorted(before.values())


def test_tier_change_updates_counts_and_survivors(folder, cull, client, app):
    cull(folder)
    result = set_tier(client, folder / 'a.jpg', 'blurry')
    assert (result['sharp'], result['soft'], result['blurry']) == (2, 0, 2)
    assert str(folder / 'a.jpg') not in app.state['cull']['sharp_paths']
    result = set_tier(client, folder / 'a.jpg', 'soft')
    assert (result['sharp'], result['soft'], result['blurry']) == (2, 1, 1)
    assert app.state['cull']['sharp_paths'].count(str(folder / 'a.jpg')) == 1


def test_tier_change_of_an_unknown_photo(folder, cull, client):
    cull(folder)
    before = snapshot(folder)
    response = client.post('/api/toggle-status',
                           json={'path': str(folder / 'nope.jpg'), 'tier': 'blurry'})
    assert response.status_code == 404
    assert snapshot(folder) == before


def test_dedup_moves_duplicates_only_with_auto_move_on(folder, dedup, client):
    save(folder / 'copy.jpg', scene(0))
    before = snapshot(folder)
    dedup(folder)
    assert snapshot(folder) == before

    client.post('/api/set-auto', json={'step': 'dedup', 'enabled': True})
    kept = dedup(folder)
    after = snapshot(folder)
    (moved,) = set(before) - set(after)
    assert moved in ('a.jpg', 'copy.jpg') and moved not in kept
    assert after[f'Duplicates/{moved}'] == before[moved]
    assert len(after) == len(before)


def test_moved_duplicates_do_not_come_back(folder, cull, dedup, rank, client, app):
    save(folder / 'copy.jpg', scene(0))
    cull(folder)
    client.post('/api/set-auto', json={'step': 'dedup', 'enabled': True})
    kept = dedup(folder)
    assert len(kept) == 3
    assert dedup(folder) == kept
    # Cull still lists the moved duplicate, and Rank falls back on Cull here.
    set_tier(client, folder / 'b.jpg', 'blurry')
    assert len(rank(folder)) == app.state['rank']['total'] == 2


def test_moving_duplicates_never_overwrites(folder, dedup, client):
    save(folder / 'copy.jpg', scene(0))
    for name in ('a.jpg', 'copy.jpg'):
        (folder / 'Duplicates').mkdir(exist_ok=True)
        (folder / 'Duplicates' / name).write_bytes(b'earlier ' + name.encode())
    before = snapshot(folder)
    client.post('/api/set-auto', json={'step': 'dedup', 'enabled': True})
    dedup(folder)
    after = snapshot(folder)
    assert sorted(after.values()) == sorted(before.values())
    for name in ('a.jpg', 'copy.jpg'):
        assert after[f'Duplicates/{name}'] == b'earlier ' + name.encode()
