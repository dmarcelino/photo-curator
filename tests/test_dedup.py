"""Which photos Dedup treats as the same, and which frame it keeps."""

import json

import numpy as np
import pytest
from helpers import OLD_SIG_CACHE, add_details, blurred, save, scene
from PIL import Image

from photo_dedup_batch import FastBatchDeduplicator


class Score:
    def __init__(self, path, overall_score=0.0, focus=0.0):
        self.path, self.filename = str(path), str(path)
        self.overall_score, self.focus = overall_score, focus


def reframed(shift):
    """The same scene twice, the second time with the camera moved a little."""
    wide = scene(1, (1000, 700))
    return (wide.crop((0, 0, 800, 600)),
            wide.crop((shift, shift // 2, 800 + shift, 600 + shift // 2)))


def lookalikes():
    """Two scenes with the same broad colours but different content."""
    layout = np.random.default_rng(1).integers(0, 255, (6, 8, 3), dtype=np.uint8)
    base = Image.fromarray(layout).resize((800, 600), Image.Resampling.BICUBIC)
    return add_details(base, 101), add_details(base, 201)


def similarity(folder):
    dd = FastBatchDeduplicator()
    a, b = (dd._signature(str(p)) for p in sorted(folder.glob('*.jpg')))
    return dd._sig_similarity(a, b)


def test_identical_photos_collapse(tmp_path, dedup):
    for name in ('a.jpg', 'b.png', 'c.jpg'):
        save(tmp_path / name, scene(1))
    save(tmp_path / 'other.jpg', scene(2))
    kept = dedup(tmp_path)
    assert len(kept) == 2 and 'other.jpg' in kept


def test_different_scenes_all_stay(tmp_path, dedup, app):
    expected = [save(tmp_path / f'{i}.jpg', scene(i)).name for i in range(6)]
    assert dedup(tmp_path) == expected
    assert app.state['dedup']['groups'] == 6


def test_different_scenes_in_the_same_second_stay(tmp_path, dedup):
    for i in range(4):
        save(tmp_path / f'{i}.jpg', scene(i), taken='2024:06:01 12:00:00')
    assert len(dedup(tmp_path)) == 4


def test_lookalikes_stay_apart(tmp_path, dedup):
    """The hashes are close enough to merge; the ORB check says no."""
    for name, img in zip('ab', lookalikes()):
        save(tmp_path / f'{name}.jpg', img)
    assert 0.80 < similarity(tmp_path) < 0.92
    assert dedup(tmp_path) == ['a.jpg', 'b.jpg']


def test_the_same_scene_reframed_collapses(tmp_path, dedup):
    """Hashes as close as the lookalikes', but here the ORB check says yes."""
    for name, img in zip('ab', reframed(40)):
        save(tmp_path / f'{name}.jpg', img)
    assert 0.80 < similarity(tmp_path) < 0.92
    assert len(dedup(tmp_path)) == 1


@pytest.mark.parametrize('first, second, kept', [
    ('2024:06:01 12:00:00', '2024:06:01 12:00:00', 1),
    ('2024:06:01 12:00:00', '2024:06:01 12:00:03', 1),
    ('2024:06:01 12:00:03', '2024:06:01 12:00:00', 1),
    ('2024:06:01 12:00:00', '2024:06:01 12:00:04', 2),
    ('2024:06:01 12:00:00', '2024:06:02 12:00:00', 2),
    ('2024:06:01 12:00:00', None, 2),
    (None, None, 2),      # file dates are equal here, and must not count
])
def test_only_a_burst_gets_the_relaxed_bar(tmp_path, dedup, first, second, kept):
    a, b = reframed(60)
    save(tmp_path / 'a.jpg', a, taken=first)
    save(tmp_path / 'b.jpg', b, taken=second)
    assert 0.68 < similarity(tmp_path) < 0.80
    assert len(dedup(tmp_path)) == kept


@pytest.mark.parametrize('first, second, kept', [
    ('2024:06:01 12:00:00', '2024:06:02 12:00:00', 2),
    ('2024:06:01 12:00:00', '2024:06:01 12:00:02', 1),
    (None, None, 2),
])
def test_exporting_together_is_not_a_burst(tmp_path, dedup, first, second, kept):
    """Editors set the modified date to the moment of export."""
    for name, img, taken in zip('ab', reframed(60), (first, second)):
        exif = Image.Exif()
        exif[0x0132] = '2024:07:01 09:00:00'
        if taken:
            exif.get_ifd(0x8769)[0x9003] = taken
        save(tmp_path / f'{name}.jpg', img, exif=exif)
    assert len(dedup(tmp_path)) == kept


def test_threshold_is_respected(tmp_path, dedup):
    for name, img in zip('ab', reframed(60)):
        save(tmp_path / f'{name}.jpg', img)
    assert len(dedup(tmp_path, threshold=0.8)) == 2
    assert len(dedup(tmp_path, threshold=0.7)) == 1


@pytest.mark.parametrize('sharp_one', ['a.jpg', 'b.jpg', 'c.jpg'])
def test_the_sharpest_frame_is_kept(tmp_path, dedup, app, sharp_one):
    for name in ('a.jpg', 'b.jpg', 'c.jpg'):
        img = scene(1)
        save(tmp_path / name, img if name == sharp_one else blurred(img, 2))
    assert dedup(tmp_path) == [sharp_one]
    (card,) = app.state['dedup']['photos']
    assert (card['name'], card['group']) == (sharp_one, 3)


def test_unreadable_files_are_never_duplicates(tmp_path, dedup):
    """An unreadable FIRST file once crashed the whole run."""
    (tmp_path / '0-broken.jpg').write_bytes(b'not a photo')
    save(tmp_path / '1.jpg', scene(1))
    (tmp_path / '2-broken.jpg').write_bytes(b'not a photo')
    save(tmp_path / '3.jpg', scene(1))
    kept = dedup(tmp_path)
    assert len(kept) == 3
    assert {'0-broken.jpg', '2-broken.jpg'} < set(kept)


def test_duplicates_are_found_however_far_apart():
    """Also takes the matching arrays past their first size, 64."""
    dd = FastBatchDeduplicator()
    rng = np.random.default_rng(0)
    signatures = [rng.integers(0, 2, 192).astype(bool) for _ in range(200)]
    for i, signature in enumerate(signatures):
        dd._sig_cache[f'{i}'] = dd._sig_cache[f'{i} again'] = signature
    assert all(dd.add_photo(Score(i)) for i in range(200))
    assert not any(dd.add_photo(Score(f'{i} again')) for i in range(200))
    assert [len(c.members) for c in dd.clusters] == [2] * 200


def test_a_better_frame_takes_over_its_group():
    dd = FastBatchDeduplicator()
    for name in 'abc':
        dd._sig_cache[name] = np.ones(192, dtype=bool)
    for name, overall, focus in (('a', 50, 0), ('b', 70, 0), ('c', 70, 10)):
        dd.add_photo(Score(name, overall, focus))
        assert [s.path for s in dd.current_survivors()] == [name]


@pytest.fixture
def sig_cache(tmp_path, app):
    return app._signature_cache_path(tmp_path)


def test_a_second_run_uses_the_saved_signatures(tmp_path, dedup, sig_cache):
    for i in range(3):
        save(tmp_path / f'{i}.jpg', scene(i % 2))
    first = dedup(tmp_path)
    assert not (tmp_path / OLD_SIG_CACHE).exists()
    saved = json.loads(sig_cache.read_text())
    assert len(saved) == 3

    # Swapping the saved signatures must show, or the cache isn't being used.
    keys = sorted(saved)
    assert dedup(tmp_path) == first
    saved[keys[1]] = saved[keys[0]]
    sig_cache.write_text(json.dumps(saved))
    assert len(dedup(tmp_path)) == 1


def test_a_replaced_photo_gets_a_new_signature(tmp_path, dedup):
    save(tmp_path / 'a.jpg', scene(1))
    save(tmp_path / 'b.jpg', scene(1))
    assert len(dedup(tmp_path)) == 1
    save(tmp_path / 'b.jpg', scene(2, (900, 700)))
    assert len(dedup(tmp_path)) == 2


def test_a_damaged_signature_cache_is_ignored(tmp_path, dedup, sig_cache):
    save(tmp_path / 'a.jpg', scene(1))
    save(tmp_path / 'b.jpg', scene(1))
    sig_cache.write_text('{"cut off')
    assert len(dedup(tmp_path)) == 1


def test_each_folder_has_its_own_signature_cache(tmp_path, dedup, app):
    for name in ('one', 'two'):
        save(tmp_path / name / 'a.jpg', scene(1))
        dedup(tmp_path / name)
    assert len(list(app.THUMB_DIR.glob('signatures_*.json'))) == 2
