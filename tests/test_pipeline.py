"""What each stage works on: Cull feeds Dedup, and Dedup feeds Rank."""

import time
from pathlib import Path

import pytest
from helpers import blurred, names, raw_photo, save, scene

from curator import images
from curator.folders import collapse_raw_jpg_pairs, filter_ftype, list_images


@pytest.fixture
def folder(tmp_path):
    """Two sharp photos, a duplicate and a blurry one."""
    folder = tmp_path / 'photos'
    for name, img in (('1.jpg', scene(1)), ('2.jpg', scene(2)),
                      ('2copy.jpg', scene(2)), ('blurry.jpg', blurred(scene(9)))):
        save(folder / name, img)
    return folder


@pytest.fixture
def stop_after(app, monkeypatch, one_at_a_time):
    """Press Stop while the given stage reads its n-th photo."""
    def arrange(step, count):
        reader = {'cull': 'imread_bgr', 'dedup': 'imread_gray'}[step]
        read, seen = getattr(images, reader), []

        def wrapper(path):
            seen.append(path)
            if len(seen) == count:
                app.state[step]['cancel'] = True
            return read(path)
        monkeypatch.setattr(images, reader, wrapper)
    return arrange


# --------------------------------------------------------------- finding photos

def test_listing_a_folder(tmp_path):
    for name in ('b.JPG', 'a.jpeg', 'c.png', 'd.CR2', 'e.heic',
                 '._a.jpeg', '.hidden.jpg', 'notes.txt', 'noextension'):
        (tmp_path / name).touch()
    (tmp_path / 'Blurred').mkdir()
    (tmp_path / 'Blurred' / 'old.jpg').touch()
    (tmp_path / 'folder.jpg').mkdir()
    assert set(names(list_images(tmp_path))) == {'a.jpeg', 'b.JPG', 'c.png', 'd.CR2', 'e.heic'}
    assert list_images(tmp_path / 'missing') == []


# ---------------------------------------------------------------- stage handoff

def test_dedup_uses_a_finished_cull(folder, cull, dedup):
    cull(folder)
    assert len(dedup(folder)) == 2


def test_rank_uses_a_finished_dedup(folder, cull, dedup, rank):
    cull(folder)
    kept = dedup(folder)
    assert rank(folder) == kept and len(kept) == 2


def test_rank_uses_a_finished_cull_when_dedup_is_skipped(folder, cull, rank):
    cull(folder)
    assert rank(folder) == ['1.jpg', '2.jpg', '2copy.jpg']


def test_each_stage_works_on_its_own(folder, dedup, rank):
    assert rank(folder) == ['1.jpg', '2.jpg', '2copy.jpg', 'blurry.jpg']
    assert len(dedup(folder)) == 3


def test_a_stopped_cull_is_not_passed_on(folder, cull, dedup, rank, app, stop_after):
    stop_after('cull', 2)
    assert set(cull(folder)) == {'1.jpg', '2.jpg'}
    assert app.state['cull']['status'].startswith('Stopped at 2/4')
    assert len(rank(folder)) == 4
    assert len(dedup(folder)) == 3


def test_a_stopped_dedup_is_not_passed_on(folder, cull, dedup, rank, app, stop_after):
    cull(folder)
    stop_after('dedup', 1)
    assert dedup(folder) == ['1.jpg']
    assert app.state['dedup']['status'].startswith('Stopped')
    assert rank(folder) == ['1.jpg', '2.jpg', '2copy.jpg']


def test_results_from_another_folder_are_not_used(folder, tmp_path, cull, dedup, rank):
    cull(folder)
    dedup(folder)
    other = tmp_path / 'other'
    save(other / 'x.jpg', scene(5))
    save(other / 'y.jpg', blurred(scene(6)))
    assert rank(other) == ['x.jpg', 'y.jpg']
    assert dedup(other) == ['x.jpg', 'y.jpg']


def test_dedup_follows_a_manual_tier_change(folder, cull, dedup, client):
    cull(folder)
    client.post('/api/toggle-status', json={'path': str(folder / '1.jpg'), 'tier': 'blurry'})
    client.post('/api/toggle-status', json={'path': str(folder / 'blurry.jpg'), 'tier': 'soft'})
    kept = dedup(folder)
    assert '1.jpg' not in kept and 'blurry.jpg' in kept


def test_rank_ignores_a_dedup_older_than_the_cull(folder, cull, dedup, rank, app):
    cull(folder)
    dedup(folder)
    save(folder / 'new.jpg', scene(3))
    cull(folder)
    assert rank(folder) == ['1.jpg', '2.jpg', '2copy.jpg', 'new.jpg']
    assert 'run Dedup again' in app.state['rank']['status']
    dedup(folder)
    assert len(rank(folder)) == 3
    assert 'run Dedup again' not in app.state['rank']['status']


def test_rank_ignores_a_dedup_older_than_a_tier_change(folder, cull, dedup, rank, client):
    cull(folder)
    dedup(folder)
    client.post('/api/toggle-status', json={'path': str(folder / '1.jpg'), 'tier': 'blurry'})
    assert rank(folder) == ['2.jpg', '2copy.jpg']


def test_a_tier_change_during_dedup_counts_too(folder, cull, dedup, rank, client, app, monkeypatch,
                                               one_at_a_time):
    cull(folder)
    read, path = images.imread_gray, str(folder / '1.jpg')

    def change_tier_then_read(p):
        client.post('/api/toggle-status', json={'path': path, 'tier': 'blurry'})
        return read(p)
    monkeypatch.setattr(images, 'imread_gray', change_tier_then_read)
    assert '1.jpg' in dedup(folder)
    assert rank(folder) == ['2.jpg', '2copy.jpg']


def test_changes_that_do_not_affect_dedup_keep_it(folder, tmp_path, cull, dedup, rank, client):
    cull(folder)
    kept = dedup(folder)
    client.post('/api/toggle-status', json={'path': str(folder / '1.jpg'), 'tier': 'soft'})
    save(tmp_path / 'other' / 'x.jpg', scene(5))
    cull(tmp_path / 'other')
    assert rank(folder) == kept and len(kept) == 2


def test_cull_reports_unreadable_files(folder, cull, dedup, client):
    (folder / 'broken.jpg').write_bytes(b'not a photo')
    assert len(cull(folder)) == 4
    status = client.get('/api/progress/cull').json['status']
    assert status.startswith('Done') and "couldn't read 1 file: broken.jpg" in status
    assert (folder / 'broken.jpg').read_bytes() == b'not a photo'
    assert len(dedup(folder)) == 2

    for i in range(4):
        (folder / f'broken{i}.jpg').write_bytes(b'not a photo')
    cull(folder)
    assert ("couldn't read 5 files: broken.jpg, broken0.jpg, broken1.jpg and 2 more"
            in client.get('/api/progress/cull').json['status'])


def test_cull_mentions_no_unreadable_files_when_there_are_none(folder, cull, app):
    cull(folder)
    assert "couldn't read" not in app.state['cull']['status']


def test_an_empty_folder(tmp_path, cull, dedup, rank, app):
    assert (cull(tmp_path), dedup(tmp_path), rank(tmp_path)) == ({}, [], [])
    assert app.state['dedup']['status'] == 'No images'
    assert app.state['rank']['status'] == 'No images to rank'
    assert not any(app.state[step]['running'] for step in ('cull', 'dedup', 'rank'))


# ------------------------------------------------------------ RAW / JPG filters

@pytest.mark.parametrize('ftype, expected', [
    ('all', ['a.jpg', 'b.JPEG', 'c.CR2', 'd.nef', 'e.heic', 'f.png']),
    ('', ['a.jpg', 'b.JPEG', 'c.CR2', 'd.nef', 'e.heic', 'f.png']),
    ('raw', ['c.CR2', 'd.nef']),
    ('heic', ['e.heic']),
    ('jpg', ['a.jpg', 'b.JPEG', 'f.png']),       # "JPG" means everything else
    ('ext:nef', ['d.nef']),
    ('ext:jpg', ['a.jpg', 'b.JPEG']),
])
def test_type_filter(ftype, expected):
    everything = ['a.jpg', 'b.JPEG', 'c.CR2', 'd.nef', 'e.heic', 'f.png']
    assert filter_ftype(everything, ftype) == expected


@pytest.mark.parametrize('prefer, expected, pairs', [
    ('both', ['x/1.JPG', 'x/1.CR2', 'x/2.CR2', 'x/3.jpg', 'y/2.jpg', 'x/4.heic', 'x/4.dng'], 0),
    ('raw', ['x/1.CR2', 'x/2.CR2', 'x/3.jpg', 'y/2.jpg', 'x/4.dng'], 2),
    ('jpg', ['x/1.JPG', 'x/2.CR2', 'x/3.jpg', 'y/2.jpg', 'x/4.heic'], 2),
])
def test_raw_jpg_pairs(prefer, expected, pairs):
    """Only the same name in the same folder is a pair; singles always stay."""
    everything = ['x/1.JPG', 'x/1.CR2', 'x/2.CR2', 'x/3.jpg', 'y/2.jpg', 'x/4.heic', 'x/4.dng']
    assert collapse_raw_jpg_pairs(everything, prefer) == (expected, pairs)


def test_filter_and_pairs_apply_to_dedup_and_rank(tmp_path, dedup, rank, app):
    raw_photo(tmp_path / 'pair.rw2')
    save(tmp_path / 'pair.jpg', scene(1))
    save(tmp_path / 'single.jpg', scene(2))

    assert rank(tmp_path, ftype='raw') == ['pair.rw2']
    assert rank(tmp_path, pair='raw') == ['pair.rw2', 'single.jpg']
    assert rank(tmp_path, pair='jpg') == ['pair.jpg', 'single.jpg']
    assert rank(tmp_path, ftype='heic') == []
    assert app.state['rank']['status'] == 'No HEIC images to rank'

    assert dedup(tmp_path, ftype='raw') == ['pair.rw2']
    assert dedup(tmp_path, pair='raw') == ['pair.rw2', 'single.jpg']
    assert dedup(tmp_path, pair='jpg') == ['pair.jpg', 'single.jpg']


# --------------------------------------------------------------- over the server

def test_a_full_run_the_way_the_page_does_it(folder, client, app):
    def run(step, **options):
        response = client.post(f'/api/run/{step}', json={'folder': str(folder), **options})
        assert response.json == {'ok': True}
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            progress = client.get(f'/api/progress/{step}').json
            if progress['status'].startswith(('Done', 'Error')) and not progress['running']:
                return progress
            time.sleep(0.02)
        pytest.fail(f'{step} did not finish: {progress}')

    result = run('cull', opt=1.0, adaptive=True, rescue=False)
    assert result['progress'] == 100
    assert result['stats'] == {'images': 4, 'sharp': 3, 'soft': 0, 'blurry': 1}
    result = run('dedup', opt=0.8, ftype='all', pair='both')
    assert result['stats'] == {'groups': 2}
    result = run('rank', topn=1, ftype='all', pair='both')
    assert result['stats'] == {'images': 2}
    assert [p['rank'] for p in result['photos']] == [1]
    assert app.load_recents() == [str(folder)]


def test_unknown_steps_are_refused(client):
    assert client.post('/api/run/nope', json={}).status_code == 404
    assert client.post('/api/stop/nope').status_code == 404
    assert client.get('/api/progress/nope').status_code == 404


def test_recent_folders_are_unique_newest_first_and_at_most_eight(app):
    for i in range(10):
        app.save_recent(f'/photos/{i}')
    app.save_recent('/photos/5')
    assert app.load_recents() == [f'/photos/{i}' for i in (5, 9, 8, 7, 6, 4, 3, 2)]


def test_camera_cards_are_found(tmp_path, app):
    for photo in ('CARD1/DCIM/100CANON/IMG_1.CR2', 'CARD2/DCIM/2024/100MSDCF/DSC1.ARW',
                  'CARD3/DCIM/loose.jpg', 'CARD4/DCIM/MISC/x.jpg', 'DISK/Photos/x.jpg',
                  'CARD5/DCIM/100NIKON/readme.txt'):
        (tmp_path / photo).parent.mkdir(parents=True)
        (tmp_path / photo).touch()
    found = [(Path(c['path']).relative_to(tmp_path).as_posix(), c['brand'])
             for c in app.detect_sd_cards(tmp_path)]
    assert found == [('CARD1/DCIM/100CANON', 'Canon'),
                     ('CARD2/DCIM/2024/100MSDCF', 'Sony'),
                     ('CARD3/DCIM', None)]
