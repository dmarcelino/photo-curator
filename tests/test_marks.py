"""Blurry and duplicate are labels: they decide what later steps use, and the
files stay where they are."""

import shutil

import pytest
from helpers import blurred, save, scene, snapshot
from page_helpers import whole_page

from curator import images, store


@pytest.fixture
def folder(tmp_path):
    """Three sharp photos and a blurry one."""
    folder = tmp_path / 'photos'
    for seed, name in enumerate(('a.jpg', 'b.jpg', 'c.jpg')):
        save(folder / name, scene(seed))
    save(folder / 'blurry.jpg', blurred(scene(9)))
    return folder


def set_tier(client, path, tier):
    response = client.post('/api/toggle-status', json={'path': str(path), 'tier': tier})
    assert response.status_code == 200
    return response.json


def test_marking_a_photo_moves_nothing(folder, cull, client):
    (folder / 'Blurred').mkdir()      # from an earlier version, which moved files into it
    cull(folder)
    before = snapshot(folder)
    paths = {p['path'] for p in client.get('/api/progress/cull').json['photos']}
    for name, tier in (('a.jpg', 'blurry'), ('b.jpg', 'soft'), ('blurry.jpg', 'sharp'),
                       ('a.jpg', 'sharp'), ('blurry.jpg', 'blurry')):
        set_tier(client, folder / name, tier)
        photos = client.get('/api/progress/cull').json['photos']
        assert {p['path'] for p in photos} == paths
        assert {p['name']: p['tier'] for p in photos}[name] == tier
    assert snapshot(folder) == before


def test_a_tier_change_updates_the_counts(folder, cull, client):
    cull(folder)
    result = set_tier(client, folder / 'a.jpg', 'blurry')
    assert (result['sharp'], result['soft'], result['blurry']) == (2, 0, 2)
    result = set_tier(client, folder / 'a.jpg', 'soft')
    assert (result['sharp'], result['soft'], result['blurry']) == (2, 1, 1)


def test_later_steps_follow_the_label(folder, cull, dedup, rank, client):
    cull(folder)
    set_tier(client, folder / 'a.jpg', 'blurry')
    assert rank(folder) == dedup(folder) == ['b.jpg', 'c.jpg']
    set_tier(client, folder / 'a.jpg', 'soft')
    set_tier(client, folder / 'blurry.jpg', 'sharp')
    set_tier(client, folder / 'blurry.jpg', 'soft')      # already kept: not listed twice
    everything = ['a.jpg', 'b.jpg', 'blurry.jpg', 'c.jpg']
    assert sorted(rank(folder)) == sorted(dedup(folder)) == everything


def test_nothing_is_left_when_every_photo_is_blurry(folder, cull, dedup, rank, client, app):
    cull(folder)
    for name in ('a.jpg', 'b.jpg', 'c.jpg'):
        set_tier(client, folder / name, 'blurry')
    assert rank(folder) == dedup(folder) == rank(folder) == []
    assert app.state['dedup']['status'] == 'No images'
    assert app.state['rank']['status'] == 'No images to rank'


def restart(app):
    store._checked.clear()
    app.state['cull'].update(photos=[], sharp_paths=[], complete=False)


@pytest.mark.parametrize('restarted', [False, True])
def test_manual_marks_survive_another_cull(folder, cull, rank, client, app, restarted):
    before = snapshot(folder)
    measured = cull(folder)
    assert 'marked by hand' not in app.state['cull']['status']
    set_tier(client, folder / 'a.jpg', 'blurry')
    set_tier(client, folder / 'blurry.jpg', 'soft')
    if restarted:
        restart(app)
    strict = cull(folder, strictness=2.0)
    assert (strict['a.jpg'], strict['blurry.jpg']) == ('blurry', 'soft')
    assert cull(folder) == {**measured, 'a.jpg': 'blurry', 'blurry.jpg': 'soft'}
    assert (app.state['cull']['soft'], app.state['cull']['blurry']) == (1, 1)
    assert '2 marked by hand' in app.state['cull']['status']
    assert sorted(rank(folder)) == ['b.jpg', 'blurry.jpg', 'c.jpg']
    assert snapshot(folder) == before


def test_a_mark_made_while_cull_runs_is_kept(folder, cull, client, monkeypatch, one_at_a_time,
                                             in_worker):
    cull(folder)
    save(folder / 'c.jpg', scene(7))         # so that something has to be read
    read = images.imread_bgr

    @in_worker
    def mark_then_read(path):
        if path.endswith('c.jpg'):
            set_tier(client, folder / 'a.jpg', 'blurry')
        return read(path)
    monkeypatch.setattr(images, 'imread_bgr', mark_then_read)
    assert cull(folder)['a.jpg'] == 'blurry'


def test_a_replaced_photo_does_not_inherit_the_mark(folder, cull, client):
    cull(folder)
    set_tier(client, folder / 'a.jpg', 'blurry')
    save(folder / 'a.jpg', scene(5, (900, 700)))
    assert cull(folder)['a.jpg'] == 'sharp'


def test_marks_belong_to_one_folder(folder, cull, client):
    cull(folder)
    set_tier(client, folder / 'a.jpg', 'blurry')
    other = folder.with_name('other')
    shutil.copytree(folder, other)       # same names, dates and sizes
    assert cull(other)['a.jpg'] == 'sharp'


def test_a_renamed_photo_keeps_its_mark(folder, cull, dedup, client):
    cull(folder)
    set_tier(client, folder / 'a.jpg', 'blurry')
    (folder / 'a.jpg').rename(folder / 'renamed.jpg')
    assert cull(folder)['renamed.jpg'] == 'blurry'
    assert dedup(folder) == ['b.jpg', 'c.jpg']


def test_a_copy_does_not_get_the_mark(folder, cull, client, app):
    cull(folder)
    set_tier(client, folder / 'a.jpg', 'blurry')
    shutil.copy2(folder / 'a.jpg', folder / 'copy.jpg')
    tiers = cull(folder)
    assert (tiers['a.jpg'], tiers['copy.jpg']) == ('blurry', 'sharp')
    assert '1 marked by hand' in app.state['cull']['status']


def test_tier_change_of_an_unknown_photo(folder, cull, client):
    cull(folder)
    before = client.get('/api/progress/cull').json
    response = client.post('/api/toggle-status',
                           json={'path': str(folder / 'nope.jpg'), 'tier': 'blurry'})
    assert response.status_code == 404
    assert client.get('/api/progress/cull').json == before


def test_duplicates_stay_where_they_are(folder, dedup, rank):
    save(folder / 'copy.jpg', scene(0))
    before = snapshot(folder)
    kept = dedup(folder)
    assert len(kept) == 4 and len({'a.jpg', 'copy.jpg'} & set(kept)) == 1
    assert rank(folder) == kept
    assert snapshot(folder) == before


@pytest.mark.parametrize('route', ['/api/move-blurry', '/api/set-auto'])
def test_the_operations_that_moved_files_are_gone(folder, cull, client, route):
    cull(folder)
    before = snapshot(folder)
    assert client.post(route, json={'step': 'dedup', 'enabled': True}).status_code == 404
    assert snapshot(folder) == before
    page = whole_page(client)
    assert route not in page and 'Blurred/' not in page and 'Duplicates/' not in page
