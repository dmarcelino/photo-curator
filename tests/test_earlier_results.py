"""Whether Rank uses the results of the steps before it, if they were made with something
else than what Rank gets."""

import pytest
from helpers import blurred, raw_photo, save, scene, selected
from page_helpers import names, start
from step_helpers import KnownDefect, contract

from curator import images


@pytest.fixture
def raw_and_jpg(tmp_path):
    """One shot as a RAW file and as a JPG, of which Dedup keeps the JPG."""
    folder = tmp_path / 'photos'
    raw = raw_photo(folder / 'shot.rw2')
    save(folder / 'shot.jpg', images.open_image_pil(raw).convert('RGB'))
    return folder


@pytest.mark.xfail(strict=True, raises=KnownDefect, reason=(
    'REF-013: Rank uses a Dedup that was made with another file type or pair setting'))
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
    with contract():
        assert names(ranked) == ['shot.rw2']
        assert 'dedup again' in ranked['status'].lower()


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
