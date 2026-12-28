"""Tiers, groups and the selection follow from saved values and settings."""

import numpy as np
import pytest
from helpers import blurred, raw_photo, save, scene

from curator import decide
from curator.dedup import FastBatchDeduplicator
from curator.pipeline import Settings, run
from curator.ranking import PhotoScoreV3
from curator.store import open_store


def process(folder, **settings):
    with open_store() as store:
        return run(store, str(folder), Settings(**settings), lambda *progress: None)


# ---------------------------------------------------------------------------- tiers

VALUES = {name: {'sharpness': sharpness, 'quality': quality} for name, sharpness, quality in (
    ('a', 400, 50), ('b', 300, 40), ('c', 150, 45), ('d', 60, 30))}


def tiers(marks={}, **settings):
    return {n: t for n, (t, _) in decide.tiers(VALUES, Settings(**settings), marks).items()}


def test_tiers_follow_the_settings():
    # The median is 225, so the limits are 56.25 and 157.5.
    assert tiers() == {'a': 'sharp', 'b': 'sharp', 'c': 'soft', 'd': 'soft'}
    assert tiers(strictness=1.6) == {'a': 'sharp', 'b': 'sharp', 'c': 'soft', 'd': 'blurry'}
    assert tiers(adaptive=False) == {'a': 'sharp', 'b': 'sharp', 'c': 'soft', 'd': 'blurry'}


def test_marks_win_over_the_measured_tier():
    assert tiers({'a': 'blurry', 'd': 'sharp', 'gone': 'soft'}) == {
        'a': 'blurry', 'b': 'sharp', 'c': 'soft', 'd': 'sharp'}


def test_no_photos():
    assert decide.tiers({}, Settings(), {}) == {}


# --------------------------------------------------------------------------- groups

def signature(*changed):
    """192 bits, of which the given ranges are flipped."""
    bits = np.zeros(192, dtype=bool)
    for start, stop in changed:
        bits[start:stop] ^= True
    return bits


ONE, BETWEEN, OTHER = signature((0, 14)), signature(), signature((100, 114))


def test_a_left_out_photo_between_two_others():
    """It is like both, but they are not like each other."""
    groups = FastBatchDeduplicator()
    groups.add_photo('one', 10, ONE, None)
    groups.add_photo('other', 10, OTHER, None)
    groups.add_photo('between', 99, BETWEEN, None, left_out=True)
    assert [(c.best, c.members) for c in groups.clusters] == [
        ('one', ['one', 'between']), ('other', ['other'])]

    # In one pass, by name, it would have pulled the other two together.
    groups = FastBatchDeduplicator()
    for name, sharpness, bits in (('a', 10, ONE), ('b', 99, BETWEEN), ('c', 10, OTHER)):
        groups.add_photo(name, sharpness, bits, None)
    assert len(groups.clusters) == 1


def test_left_out_photos_form_their_own_groups():
    groups = FastBatchDeduplicator()
    groups.add_photo('sharp', 50, ONE, None)
    for name, sharpness in (('x', 5), ('y', 9), ('z', 7)):
        groups.add_photo(name, sharpness, signature((40, 140)), None, left_out=True)
    assert [(c.best, c.members, c.left_out) for c in groups.clusters] == [
        ('sharp', ['sharp'], False), ('y', ['x', 'y', 'z'], True)]


def test_a_blurry_photo_joins_the_sharp_one_it_resembles(tmp_path):
    save(tmp_path / 'a-blurry.jpg', blurred(scene(1)))
    save(tmp_path / 'b.jpg', scene(1))
    save(tmp_path / 'c.jpg', scene(2))
    result = process(tmp_path)
    assert result.tiers['a-blurry.jpg'] == 'blurry'
    assert result.groups == {'a-blurry.jpg': 'b.jpg', 'b.jpg': 'b.jpg', 'c.jpg': 'c.jpg'}
    assert set(result.scores) == {'a-blurry.jpg', 'b.jpg', 'c.jpg'}


# ------------------------------------------------------------------------ selection

@pytest.fixture
def folder(tmp_path):
    folder = tmp_path / 'photos'
    save(folder / 'one.jpg', scene(1))
    save(folder / 'one again.png', blurred(scene(1), 0.5))
    save(folder / 'two.jpg', scene(2))
    save(folder / 'three.jpg', scene(3))
    save(folder / 'blurry.jpg', blurred(scene(4)))
    save(folder / 'phone.heic', scene(5))
    save(folder / 'pair.jpg', scene(6))
    raw_photo(folder / 'pair.rw2')
    (folder / 'broken.jpg').write_bytes(b'not a photo')
    return folder


def test_every_photo_has_one_reason(folder):
    result = process(folder, top=3, pairs='raw')
    names = [d.name for d in result.decisions]
    assert names == sorted(p.name for p in folder.iterdir())
    reasons = {d.name: d.reason for d in result.decisions}
    assert reasons.pop('blurry.jpg') == 'blurry'
    assert reasons.pop('broken.jpg') == 'unreadable'
    assert reasons.pop('one again.png') == 'similar'
    assert reasons.pop('pair.jpg') == 'pair'
    assert sorted(reasons.values()) == ['below top', 'below top', 'selected', 'selected', 'selected']
    assert [d.rank for d in result.selected()] == [1, 2, 3]
    (similar,) = [d for d in result.decisions if d.reason == 'similar']
    assert similar.represented_by == 'one.jpg'
    assert set(result.scores) == set(names) - {'broken.jpg'}


def test_another_file_type(folder):
    result = process(folder, type='heic')
    reasons = {d.name: d.reason for d in result.decisions}
    assert reasons.pop('phone.heic') == 'selected'
    assert reasons.pop('blurry.jpg') == 'blurry' and reasons.pop('broken.jpg') == 'unreadable'
    assert set(reasons.values()) == {'other type'}


def test_nothing_can_be_selected(tmp_path):
    for seed in range(3):
        save(tmp_path / f'{seed}.jpg', blurred(scene(seed)))
    with open_store() as store:
        store.photos(tmp_path, [])
        for path in tmp_path.iterdir():
            store.set_mark(path, 'blurry')
    result = process(tmp_path)
    assert {d.reason for d in result.decisions} == {'blurry'}
    assert result.selected() == [] and len(result.scores) == 3


def test_equal_scores_keep_their_order():
    scores = [PhotoScoreV3(name, name, sharpness=value)
              for name, value in (('b', 5), ('a', 5), ('c', 9))]
    assert [s.filename for s in decide.ranked(scores, Settings().weights)] == ['c', 'b', 'a']
