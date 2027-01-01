"""Which photos Dedup treats as the same, and which frame it keeps."""

import numpy as np
import pytest
from helpers import add_details, blurred, save, scene
from PIL import Image

from curator.dedup import FastBatchDeduplicator, signature_and_date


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
    (a, _), (b, _) = (signature_and_date(p) for p in sorted(folder.glob('*.jpg')))
    return 1 - np.count_nonzero(a != b) / a.size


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
    assert len(dedup(tmp_path, similarity=0.8)) == 2
    assert len(dedup(tmp_path, similarity=0.7)) == 1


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
    assert all(dd.add_photo(f'{i}', 0, s, None) for i, s in enumerate(signatures))
    assert not any(dd.add_photo(f'{i} again', 0, s, None) for i, s in enumerate(signatures))
    assert [c.members for c in dd.clusters] == [[f'{i}', f'{i} again'] for i in range(200)]


def test_a_better_frame_takes_over_its_group():
    dd = FastBatchDeduplicator()
    for name, sharpness, best in (('a', 50, 'a'), ('b', 70, 'b'), ('c', 60, 'b'), ('d', 70, 'b')):
        dd.add_photo(name, sharpness, np.ones(192, dtype=bool), None)
        assert [c.best for c in dd.clusters] == [best]


def test_a_replaced_photo_gets_a_new_signature(tmp_path, dedup):
    save(tmp_path / 'a.jpg', scene(1))
    save(tmp_path / 'b.jpg', scene(1))
    assert len(dedup(tmp_path)) == 1
    save(tmp_path / 'b.jpg', scene(2, (900, 700)))
    assert len(dedup(tmp_path)) == 2


# ------------------------------------------------------------------ included photos

def burst():
    """One group of three, of which `b` is the sharpest, and a photo on its own."""
    dd = FastBatchDeduplicator()
    for name, sharpness in (('a', 50), ('b', 70), ('c', 60)):
        dd.add_photo(name, sharpness, np.ones(192, dtype=bool), None)
    dd.add_photo('other', 40, np.zeros(192, dtype=bool), None)
    return dd


def test_an_included_photo_stands_for_its_group():
    dd = burst()
    assert dd.kept() == ['b', 'other'] == dd.kept({'other', 'gone'})
    assert dd.kept({'c'}) == ['c', 'other']
    assert dd.kept({'c', 'a'}) == ['a', 'c', 'other']             # in the order of the group
    assert dd.keys({'c'}) == {'a': 'c', 'b': 'c', 'c': 'c', 'other': 'other'}
    assert dd.keys({'c', 'a'})['b'] == 'a'


def test_an_inclusion_changes_no_group():
    dd = burst()
    before = [(c.best, list(c.members)) for c in dd.clusters]
    dd.kept({'a'})
    dd.add_photo('d', 65, np.ones(192, dtype=bool), None)         # still compared with `b`
    assert [(c.best, c.members) for c in dd.clusters] == [
        (before[0][0], [*before[0][1], 'd']), before[1]]


def test_a_photo_that_was_left_out_never_stands_for_a_group():
    dd = burst()
    dd.add_photo('late', 99, np.ones(192, dtype=bool), None, left_out=True)
    dd.add_photo('alone', 99, np.tile([True, False], 96), None, left_out=True)
    assert dd.kept({'late', 'alone'}) == ['b', 'other']
    assert dd.keys({'late', 'alone'})['late'] == 'b' and dd.keys()['alone'] == 'alone'
