"""Whether Rank uses the results of the steps before it, if they were made with something
else than what Rank gets."""

from dataclasses import fields, replace

import pytest
from helpers import blurred, raw_photo, save, scene, selected
from page_helpers import names, start
from step_helpers import KnownDefect, contract

from curator import images, pipeline


@pytest.fixture
def raw_and_jpg(tmp_path):
    """One shot as a RAW file and as a JPG, of which Dedup keeps the JPG."""
    folder = tmp_path / 'photos'
    raw = raw_photo(folder / 'shot.rw2')
    save(folder / 'shot.jpg', images.open_image_pil(raw).convert('RGB'))
    return folder


def mark(client, path, tier):
    answer = client.post('/api/toggle-status', json={'path': str(path), 'tier': tier})
    assert answer.json['ok']


@pytest.mark.parametrize('asked, options', [
    ({'type': 'raw'}, ('--type', 'raw')),
    ({'pairs': 'raw'}, ('--pairs', 'raw')),
], ids=['file type', 'pairs'])
def test_rank_with_another_setting_than_dedup(raw_and_jpg, client, command, asked, options):
    start(client, 'cull', raw_and_jpg)
    assert names(start(client, 'dedup', raw_and_jpg)) == ['shot.jpg']
    ranked = start(client, 'rank', raw_and_jpg, **asked)
    code, document, _ = command(raw_and_jpg, *options)
    assert code == 0 and selected(document) == ['shot.rw2']
    # It uses what Cull kept, as after a changed mark. In this folder, that gives the same as
    # the command line, which looks for similar photos again.
    assert names(ranked) == ['shot.rw2']
    assert 'dedup again' in ranked['status'].lower()


# Another valid value for each setting than its default, as a request has it.
OTHERS = {'strictness': 0.7, 'adaptive': False, 'rescue': False, 'similarity': 0.9, 'type': 'raw',
          'pairs': 'raw', 'weights': {'color': 50}, 'top': 3, 'profile': None,
          'people_coverage': True, 'alike': 0.31, 'suggest_crops': True, 'suggest_brighter': True,
          'start': '2024-06-01T12:00', 'end': '2024-06-01T14:00'}
AGAIN = ' changed since Dedup, run Dedup again to leave out duplicates'


@pytest.fixture
def deduped(raw_and_jpg, client):
    """That shot and two other photos, after Cull and Dedup with the defaults."""
    save(raw_and_jpg / 'one.jpg', scene(1))
    save(raw_and_jpg / 'two.jpg', scene(2))
    start(client, 'cull', raw_and_jpg)
    assert sorted(names(start(client, 'dedup', raw_and_jpg))) == ['one.jpg', 'shot.jpg', 'two.jpg']
    return raw_and_jpg


@pytest.mark.parametrize('name', [field.name for field in fields(pipeline.Settings)])
def test_which_setting_makes_a_dedup_outdated(deduped, client, model, name):
    """Each on its own. A new setting needs a value here, and a line in the table."""
    outdated = 'dedup' in pipeline.MAKES_OUTDATED[name]
    if name == 'profile':                    # only the request for an export names it
        held = pipeline.defaults()
        assert outdated == bool(pipeline.outdated_by('dedup', held, replace(held, profile='x')))
        return
    if name == 'alike':
        low, high = pipeline.limits_of(name)
        assert low <= OTHERS[name] <= high and OTHERS[name] != pipeline.defaults().alike
    setting = pipeline.SETTINGS.get(name)    # None for the dates
    status = start(client, 'rank', deduped,
                   **{setting.in_request if setting else name: OTHERS[name]})['status']
    assert status.startswith('Done · ranked ')
    assert ('dedup survivors' in status) == (not outdated)
    assert ('run Dedup again' in status) == outdated


@pytest.mark.parametrize('asked, chain, ranked', [
    ({'type': 'raw'}, f'ranked 1 sharp photos · The file type{AGAIN} · RAW only (1 of 4)',
     ['shot.rw2']),
    ({'pairs': 'raw'}, f'ranked 3 sharp photos · RAW+JPG pairs{AGAIN} · 1 RAW+JPG pairs → RAW',
     ['one.jpg', 'shot.rw2', 'two.jpg']),
    ({'type': 'raw', 'pairs': 'raw'}, f'ranked 1 sharp photos · The file type and RAW+JPG pairs'
     f'{AGAIN} · RAW only (1 of 4)', ['shot.rw2']),
], ids=['file type', 'pairs', 'both'])
def test_rank_says_what_changed_since_dedup(deduped, client, asked, chain, ranked):
    progress = start(client, 'rank', deduped, **asked)
    assert progress['status'].startswith(f'Done · {chain} · elapsed ')
    assert sorted(names(progress)) == ranked


def test_a_changed_mark_is_the_reason_that_rank_names(deduped, client):
    """One note is enough, because one Dedup cures both."""
    mark(client, deduped / 'one.jpg', 'blurry')
    status = start(client, 'rank', deduped, type='raw')['status']
    assert ' · Cull changed, run Dedup again to leave out duplicates · ' in status
    assert status.count('run Dedup again') == 1 and 'since Dedup' not in status


def test_dedup_again_with_the_new_setting(deduped, client):
    assert 'run Dedup again' in start(client, 'rank', deduped, type='raw')['status']
    start(client, 'dedup', deduped, type='raw')
    ranked = start(client, 'rank', deduped, type='raw')
    assert names(ranked) == ['shot.rw2']
    assert 'dedup survivors' in ranked['status'] and 'run Dedup again' not in ranked['status']


def test_nothing_of_the_new_file_type(deduped, client):
    assert start(client, 'rank', deduped, type='heic')['status'] == 'No HEIC images to rank'


def test_similar_photos_stay_without_a_dedup_that_fits(tmp_path, client):
    """That is what the note is about."""
    folder, photo = tmp_path / 'photos', scene(1)
    save(folder / 'a.jpg', photo)
    photo.putpixel((0, 0), (1, 2, 3))
    save(folder / 'b.jpg', photo)
    start(client, 'cull', folder)
    assert len(names(start(client, 'dedup', folder))) == 1
    assert len(names(start(client, 'rank', folder))) == 1
    ranked = start(client, 'rank', folder, type='jpg')
    assert sorted(names(ranked)) == ['a.jpg', 'b.jpg'] and 'run Dedup again' in ranked['status']


@pytest.mark.xfail(strict=True, raises=KnownDefect, reason=(
    'REF-013: a folder is only recognised if it is spelled the same'))
def test_another_spelling_of_the_folder(tmp_path, client):
    folder = tmp_path / 'photos'
    save(folder / 'sharp.jpg', scene(1))
    save(folder / 'sharp too.jpg', scene(2))
    save(folder / 'blurry.jpg', blurred(scene(9)))
    culled = start(client, 'cull', folder)
    assert culled['stats']['blurry'] == 1
    ranked = start(client, 'rank', f'{folder}/')
    with contract():
        assert sorted(names(ranked)) == ['sharp too.jpg', 'sharp.jpg']
