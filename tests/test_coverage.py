"""Choosing photos so that everyone appears, with prepared values."""

import hashlib
import itertools
import random
import time
from collections import Counter, defaultdict
from dataclasses import replace

import pytest
from fake_faces import a_face

from curator import decide
from curator.coverage import BLURRED, LEFT_OUT, NO_PLACE, REMOVED, Photo, cover
from curator.pipeline import DEFAULT_WEIGHTS, Settings, with_everyone
from curator.ranking import PhotoScoreV3

SHARP, SOFT, SOFTER = 60, 10, 5              # the limit is LIMIT
LIMIT = 25


def photo(name, score, *people, group=None, standard=True, left_out=False, fixed=False, **faces):
    """Everyone in `people` has a sharp face, and those in `faces` the given one. A `fixed` one
    was included by the user."""
    return Photo(name, score, group or name, standard and not left_out, left_out,
                 {**dict.fromkeys(people, SHARP), **faces}, fixed)


def choose(photos, top, each=2, **options):
    return cover(photos, top, each, LIMIT, **options)


def scenery(count, score=90):
    """Better photos without people."""
    return [photo(f'view{i}', score - i) for i in range(count)]


# -------------------------------------------------------------------------- everyone once

def test_a_person_outside_the_standard_selection():
    photos = [*scenery(5), photo('bad', 20, 'ann'), photo('better', 30, 'ann')]
    result = choose(photos, 3)
    assert result.selected == ['view0', 'better', 'bad']           # once, and then twice
    assert result.missing == {} and result.chosen == {'better', 'bad'}
    assert result.made_room == {'view1', 'view2'}
    assert choose(photos, 1).selected == ['better']


def test_more_people_than_places():
    """Those in several photos come first, whatever the scores."""
    photos = [photo('stranger', 95, 'zoe'), *(photo(f'ann{i}', 30 + i, 'ann') for i in range(5))]
    result = choose(photos, 1)
    assert result.selected == ['ann4'] and result.missing == {'zoe': NO_PLACE}
    assert (result.people, result.covered) == (2, 1)
    assert choose(photos, 2).missing == {}


def test_a_group_photo_is_preferred_if_there_are_few_places():
    photos = [photo('ann', 90, 'ann'), photo('bob', 90, 'bob'), photo('cat', 90, 'cat'),
              photo('all', 40, 'ann', 'bob', 'cat')]
    assert choose(photos, 1).selected == ['all'] and choose(photos, 1).missing == {}


def test_equal_photos_are_chosen_by_score_and_name():
    photos = [photo('c', 50, 'ann'), photo('b', 50, 'ann'), photo('a', 40, 'ann')]
    assert choose(photos, 1).selected == ['b']


# ------------------------------------------------------------------------- similar photos

def burst(*people, score=50, **options):
    return [photo(f'burst{i}', score + i, *people, group='burst', standard=i == 0, **options)
            for i in range(5)]


def test_a_burst_is_one_appearance():
    photos = [*burst('zoe'), photo('1', 30, 'ann'), photo('2', 30, 'ann')]
    assert choose(photos, 1).missing == {'zoe': NO_PLACE}
    result = choose(photos, 10)
    assert result.selected == ['burst4', '1', '2']


def test_another_photo_of_the_group_shows_more_people():
    photos = [photo('best', 80, 'ann', 'bob', group='g'),
              photo('all', 60, 'ann', 'bob', 'cat', group='g', standard=False)]
    result = choose(photos, 5)
    assert result.selected == ['all'] and result.missing == {}


def test_a_group_whose_photo_was_chosen_for_someone_else():
    """The first photo of the group has more people, but the other one can stand in."""
    photos = [photo('two', 80, 'ann', 'bob', group='g'),
              photo('other', 60, 'cat', group='g', standard=False),
              photo('ann', 50, 'ann'), photo('bob', 50, 'bob')]
    assert choose(photos, 5).missing == {}
    assert choose(photos, 3).missing == {}


def test_two_photos_of_a_group():
    photos = [photo('ann', 80, 'ann', group='g'),
              photo('bob', 60, 'bob', group='g', standard=False)]
    result = choose(photos, 2)
    assert result.selected == ['ann', 'bob'] and result.missing == {}
    assert choose(photos, 1).missing == {'bob': NO_PLACE}
    # Not if both are shown elsewhere.
    photos += [photo('ann2', 20, 'ann'), photo('bob2', 20, 'bob')]
    groups = [n for n in choose(photos, 4).selected if n in ('ann', 'bob')]
    assert len(groups) == 1 and choose(photos, 4).missing == {}


# -------------------------------------------------------------------------- twice

def test_everyone_twice_if_possible():
    photos = [*scenery(4), *(photo(f'ann{i}', 30 + i, 'ann') for i in range(3)),
              photo('bob', 20, 'bob')]
    assert choose(photos, 4).selected == ['view0', 'ann2', 'ann1', 'bob']
    assert choose(photos, 2).selected == ['ann2', 'bob']


def test_nobody_is_shown_twice_while_someone_is_missing():
    """The first photo is only good for second appearances once the others are chosen."""
    photos = [photo('12', 50, '1', '2'), photo('13', 50, '1', '3'), photo('24', 50, '2', '4'),
              photo('5', 50, '5')]
    result = choose(photos, 3)
    assert result.missing == {} and set(result.selected) == {'13', '24', '5'}


# ------------------------------------------------------------- as often as the user chose

def several_of(*people, count=4):
    """`count` photos of each of them alone, with lower scores than the scenery."""
    return [photo(f'{who}{i}', 30 + i, who) for who in people for i in range(count)]


def times(result):
    """{person: in how many selected photos they are}, for photos that are not similar."""
    return Counter(person for name in result.selected for person in result.shows[name])


def test_three_photos_of_each_person():
    photos = [*scenery(4), *several_of('ann', 'bob')]
    assert times(choose(photos, 6, each=3)) == {'ann': 3, 'bob': 3}
    result = choose(photos, 8, each=3)
    assert result.selected == ['view0', 'view1', 'ann3', 'bob3', 'ann2', 'bob2', 'ann1', 'bob1']


def test_once_leaves_the_other_places_to_the_scores():
    photos = [*scenery(5), *several_of('ann', 'bob')]
    result = choose(photos, 5, each=1)
    assert result.selected == ['view0', 'view1', 'view2', 'ann3', 'bob3']
    assert result.chosen == {'ann3', 'bob3'} and result.missing == {}


def test_not_enough_places_for_the_last_photo():
    photos = several_of('ann', 'bob', 'cat', 'dan')
    for each in (3, 10):
        assert times(choose(photos, 8, each=each)) == dict.fromkeys(('ann', 'bob', 'cat', 'dan'), 2)


@pytest.mark.parametrize('each', [1, 2, 3, 10])
def test_someone_with_only_one_photo(each):
    photos = [*scenery(10), *several_of('ann'), photo('bob', 20, 'bob')]
    result = choose(photos, 12, each=each)
    assert len(result.selected) == 12 and result.missing == {} and 'bob' in result.selected
    assert times(result) == {'ann': min(each, 4), 'bob': 1}


def test_more_often_than_chosen():
    photos = [*(photo(f'ann{i}', 90 - i, 'ann') for i in range(5)), *scenery(5, score=50)]
    for each in (1, 2):
        result = choose(photos, 4, each=each)
        assert result.selected == ['ann0', 'ann1', 'ann2', 'ann3'] and result.chosen == set()


def test_a_third_photo_does_not_take_away_a_second_one():
    """`bob` is worth more for a third photo of bob, but then cat is only in `all`. There are
    enough places: what counts is which of the two similar photos is chosen."""
    photos = [photo('all', 71, 'ann', 'cat', 'dan'), photo('three', 69, 'ann', 'cat', 'dan', group='g'),
              photo('bob', 56, 'bob', group='g'), photo('abd', 26, 'ann', 'bob', 'dan'),
              photo('ab', 39, 'ann', 'bob')]
    for each in (2, 3, 10):
        result = choose(photos, 5, each)
        assert result.selected == ['all', 'three', 'ab', 'abd']
        assert min(times(result).values()) == 2


def a_case_with_similar_photos(seed):
    rng = random.Random(seed)
    count, people = rng.randint(8, 30), rng.randint(3, 10)
    return [Photo(f'{i}', rng.randint(200, 800) / 10,
                  f'g{rng.randint(0, count // 3)}' if rng.random() < 0.6 else f'{i}',
                  rng.random() < 0.8, rng.random() < 0.05,
                  {p: rng.randint(5, 90) for p in rng.sample(range(people), rng.randint(0, 3))})
            for i in range(count)], rng.choice((4, 8, 15, 40))


def test_a_higher_number_shows_nobody_less_often_in_many_cases():
    """Choosing step by step doesn't guarantee it, but it is so in all of these. In some of them,
    keeping photos for a third appearance alone would show one person fewer twice."""
    def at_least_twice(result):
        return replace(result, each=2).reached
    for seed in range(600):
        photos, top = a_case_with_similar_photos(seed)
        two = choose(photos, top, 2)
        for each in (3, 10):
            more = choose(photos, top, each)
            assert more.covered == two.covered and at_least_twice(more) >= at_least_twice(two), seed


# ------------------------------------------------------------------------- sharp faces

def test_a_blurred_face_is_no_appearance():
    photos = [photo('sharp background', 90, ann=SOFT), photo('sharp face', 20, 'ann')]
    result = choose(photos, 1)
    assert result.selected == ['sharp face'] and not result.blurred


def test_a_blurry_photo_with_a_sharp_face():
    photos = [*scenery(3), photo('blurry', 10, 'ann', standard=False)]
    result = choose(photos, 3)
    assert result.selected == ['view0', 'view1', 'blurry'] and result.chosen == {'blurry'}


def test_someone_in_several_photos_with_blurred_faces():
    photos = [*scenery(3), photo('1', 80, ann=SOFTER), photo('2', 20, ann=SOFT),
              photo('3', 70, ann=SOFTER)]
    result = choose(photos, 2)
    assert result.selected == ['view0', '2'] and result.missing == {}
    assert result.chosen == result.blurred == {'2'}


def test_someone_in_one_photo_with_a_blurred_face():
    photos = [*scenery(3), photo('1', 20, 'bob', ann=SOFT)]
    result = choose(photos, 2)
    assert result.missing == {'ann': BLURRED} and not result.blurred
    assert choose([*scenery(3), photo('1', 20, ann=SOFT)], 2).selected == ['view0', 'view1']
    # Also if the photo was taken five times.
    assert choose([*burst(ann=SOFT), *scenery(1)], 9).missing == {'ann': BLURRED}


# ----------------------------------------------------------------- what the user decided

def test_photos_that_the_user_left_out():
    photos = [photo('removed', 90, 'ann', left_out=True), photo('other', 20, 'ann'), *scenery(2)]
    assert choose(photos, 2).selected == ['view0', 'other']
    del photos[1]
    result = choose(photos, 9)
    assert result.selected == ['view0', 'view1'] and result.missing == {'ann': LEFT_OUT}


def test_the_only_sharp_face_was_left_out():
    photos = [photo('removed', 90, 'ann', left_out=True), photo('blurred', 20, ann=SOFT)]
    result = choose(photos, 2)
    assert result.selected == ['blurred'] and result.blurred == {'blurred'}
    photos = [photo('removed', 90, 'ann', left_out=True, group='g'),
              photo('blurred', 20, group='g', ann=SOFT)]
    assert choose(photos, 2).missing == {'ann': LEFT_OUT}            # one appearance


def test_an_included_photo_is_always_in_the_selection():
    photos = [*scenery(3), photo('mine', 5, fixed=True), photo('ann', 30, 'ann')]
    result = choose(photos, 2)
    assert result.selected == ['ann', 'mine'] and result.missing == {}
    assert result.chosen == {'ann'} and result.made_room == {'view0'}
    # Without people, it is the standard selection.
    assert choose([*scenery(3), photo('mine', 5, fixed=True)], 2).selected == ['view0', 'mine']


def test_an_included_photo_covers_whom_it_shows():
    photos = [*scenery(3), photo('mine', 5, 'ann', fixed=True), photo('better', 60, 'ann')]
    result = choose(photos, 1)
    assert result.selected == ['mine'] and result.missing == {} and result.chosen == set()
    result = choose(photos, 2)                                    # a second appearance
    assert result.selected == ['better', 'mine'] and result.chosen == {'better'}
    assert choose(photos, 3).selected == ['view0', 'better', 'mine']


def test_an_included_photo_is_not_exchanged_for_a_similar_one():
    photos = [photo('mine', 5, 'ann', group='g', fixed=True),
              photo('both', 60, 'ann', 'bob', group='g'), *scenery(2)]
    result = choose(photos, 2)
    assert 'mine' in result.selected and 'both' in result.selected       # a second one of the group
    result = choose(photos, 1)
    assert result.selected == ['mine'] and result.missing == {'bob': NO_PLACE}


def test_more_included_photos_than_places():
    photos = [*(photo(f'mine{i}', 50 - i, fixed=True) for i in range(3)), photo('ann', 90, 'ann'),
              photo('ann2', 80, 'ann')]
    result = choose(photos, 2)
    assert result.selected == ['mine0', 'mine1', 'mine2']
    assert result.missing == {'ann': NO_PLACE} and result.made_room == set()


def test_the_steps_give_the_same_with_included_photos_every_time():
    rng = random.Random(3)
    photos = [photo(f'p{i}', rng.randint(1, 99), *rng.sample(['ann', 'bob', 'cat', 'dan'], rng.randint(0, 2)),
                    group=f'g{rng.randint(0, 11)}', fixed=i % 5 == 0) for i in range(30)]
    first = choose(photos, 8)
    assert {p.name for p in photos if p.fixed} <= set(first.selected) and len(first.selected) == 8
    scores = {p.name: p.score for p in photos}
    assert first.selected == sorted(first.selected, key=lambda name: -scores[name])
    assert all(choose(photos, 8) == first for _ in range(3))


# ------------------------------------------------------------- tidying up and filling

def test_a_weak_group_photo_that_is_not_needed():
    photos = [photo('group', 10, 'ann', 'bob', 'cat'),
              *(photo(f'{who}{i}', 60 + i, who) for who in ('ann', 'bob', 'cat') for i in (1, 2))]
    result = choose(photos, 6)
    assert set(result.selected) == {p.name for p in photos[1:]} and not result.chosen
    assert choose(photos, 2).missing == {} and 'group' in choose(photos, 2).selected


def test_nearly_equal_scores_favour_those_who_appear_seldom():
    often = [photo(f'ann{i}', 90 - i, 'ann') for i in range(6)]
    seldom = [photo('bob1', 89, 'bob'), photo('bob2', 88.5, 'bob'), photo('bob3', 86, 'bob')]
    assert 'bob3' in choose([*often, *seldom], 6).selected
    assert 'bob3' not in choose([*often, *seldom], 6, balance=0).selected
    better = [photo(f'ann{i}', 99 - i, 'ann') for i in range(6)]
    assert 'bob3' not in choose([*better, *seldom], 6).selected


def test_photos_without_people_keep_their_score():
    """One of them gets the last place exactly if its score is as high as that of a photo
    whose people appear as often as average."""
    fixed = [photo(f'{who}{i}', 90, who) for who in ('ann', 'bob') for i in (1, 2)]
    for score, last in ((79, 'both'), (81, 'view')):
        photos = [*fixed, photo('both', 80, 'ann', 'bob'), photo('view', score)]
        assert last in choose(photos, 5).selected


@pytest.mark.parametrize('count', [0, 1, 5, 9])
def test_nobody_was_recognised(count):
    photos = scenery(count) + [photo('blurry', 99, standard=False)]
    result = choose(photos, 5)
    assert result.selected == [p.name for p in photos[:min(count, 5)]]
    assert (result.people, result.missing, result.made_room) == (0, {}, set())


# ------------------------------------------------------------------ many small cases

def a_case(seed):
    rng = random.Random(seed)
    count, people = rng.randint(4, 9), rng.randint(1, 6)
    photos, represented = [], set()
    for i in range(count):
        group = f'g{rng.randint(1, 4)}' if rng.random() < 0.6 else f'{i}'
        left_out = rng.random() < 0.12
        standard = not left_out and group not in represented and rng.random() < 0.85
        represented.update({group} if standard else ())
        who = [p for p in range(people) if rng.random() < 0.35]
        photos.append(Photo(f'{i}', rng.randint(20, 80), group, standard, left_out,
                            {p: (SOFTER, SOFT, 40, 60, 80)[rng.randint(0, 4)] for p in who}))
    return photos, rng.randint(1, 5)


def a_large_case(seed):
    """Like a folder: more photos and people, groups of three, and some that the user included."""
    rng = random.Random(seed)
    count, people = rng.choice((60, 120, 250)), rng.choice((8, 20, 40))
    photos = []
    for i in range(count):
        in_group = rng.random() < 0.5
        left_out = rng.random() < 0.06
        standard = not left_out and (not in_group or i % 3 == 0)
        photos.append(Photo(f'{i}', rng.randint(200, 800) / 10, f'g{i // 3}' if in_group else f'{i}',
                            standard, left_out,
                            {p: rng.randint(5, 90) for p in rng.sample(range(people), rng.randint(0, 4))},
                            fixed=standard and rng.random() < 0.03))
    return photos, rng.choice((5, 12, 30, 60))


def checksum(coverages):
    """Of everything that a selection says, whatever the order of its sets."""
    return hashlib.sha256(repr([
        (c.selected, sorted(c.chosen), sorted(c.blurred), sorted(c.made_room), c.people,
         sorted(c.missing.items())) for c in coverages]).encode()).hexdigest()[:16]


def test_everyone_twice_selects_what_it_did_before_there_was_a_number():
    """The checksums are of the code when People Coverage was a switch."""
    small, large = ([choose(*case(seed)) for seed in range(count)]
                    for case, count in ((a_case, 1500), (a_large_case, 60)))
    assert large[0].selected == ['97', '81', '21', '22', '28', '52', '10', '51', '76', '72', '108', '3']
    assert checksum(small) == 'a99a681bfd938c10'
    assert checksum(large) == 'd9bd9d0198e325f8'


def appearances(photos):
    """{person: {group: positions of photos}} as the README describes it, and those who
    are in several photos."""
    everywhere, suitable = defaultdict(set), defaultdict(list)
    for i, p in enumerate(photos):
        for person, sharpness in p.people.items():
            everywhere[person].add(p.group)
            if not p.left_out:
                suitable[person].append((-sharpness, -p.score, p.name, i))
    several = {person for person, groups in everywhere.items() if len(groups) > 1}
    result = {}
    for person, faces in suitable.items():
        good = [f for f in faces if -f[0] >= LIMIT] or (
            [min(faces)] if person in several else [])
        result[person] = {f[-1] for f in good}
    return result, several


def test_every_possible_selection_of_small_cases():
    """Choosing step by step can miss someone who could be shown with other photos. That is
    rare, and design.md of the change `people-coverage` explains it."""
    cases, short = 1500, []
    for seed in range(cases):
        photos, top = a_case(seed)
        shown, several = appearances(photos)

        def covered(selection):
            those = [person for person, where in shown.items() if where & selection]
            return sum(p in several for p in those), sum(p not in several for p in those)
        result = choose(photos, top)
        position = {p.name: i for i, p in enumerate(photos)}
        selection = {position[name] for name in result.selected}
        assert len(selection) == len(result.selected) <= top
        assert not any(photos[i].left_out for i in selection)
        assert sum(covered(selection)) == result.covered
        assert [photos[i].score for i in map(position.get, result.selected)] == sorted(
            (photos[i].score for i in selection), reverse=True)
        can = [i for i, p in enumerate(photos) if not p.left_out]
        best = max(covered(set(some)) for some in itertools.combinations(can, min(top, len(can))))
        assert covered(selection) <= best
        if covered(selection) != best:
            short.append((sum(best) - result.covered, seed))
        # No place went to a photo that nobody needs while someone could appear twice.
        def groups_of(person, among):
            return {photos[i].group for i in shown.get(person, set()) & among}
        used = {photos[i].group for i in selection}
        for person in several if result.covered == len(shown) else ():
            if len(groups_of(person, selection)) == 1 and (
                    groups_of(person, set(range(len(photos)))) - used):
                assert all(any(photos[i].group in groups_of(p, selection)
                               and len(groups_of(p, selection)) <= 2 for p in shown)
                           for i in selection), seed
        # Another order of the photos gives the same.
        again = choose(random.Random(seed).sample(photos, len(photos)), top)
        assert set(again.selected) >= result.chosen and again.missing == result.missing
    assert len(short) <= 0.01 * cases and max(short)[0] <= 1


@pytest.mark.parametrize('each', [1, 3, 10])
def test_any_number_in_small_cases(each):
    for seed in range(500):
        photos, top = a_case(seed)
        shown, _ = appearances(photos)
        result = choose(photos, top, each)
        selection = {i for i, p in enumerate(photos) if p.name in result.selected}
        assert len(selection) == len(result.selected) <= top
        assert not any(photos[i].left_out for i in selection)
        # Nobody is left out for a further appearance of someone else.
        assert result.covered == choose(photos, top, 1).covered, seed

        def groups_of(person, among):
            return {photos[i].group for i in shown.get(person, set()) & among}
        often = {person: len(groups_of(person, selection)) for person in shown}
        assert result.reached == sum(count >= each for count in often.values())
        # No place went to a photo that nobody needs while someone could appear once more.
        used = {photos[i].group for i in selection}
        for person in shown if result.covered == len(shown) else ():
            if often[person] < each and groups_of(person, set(range(len(photos)))) - used:
                assert all(any(photos[i].group in groups_of(p, selection) and often[p] <= each
                               for p in shown) for i in selection), seed
        again = choose(random.Random(seed).sample(photos, len(photos)), top, each)
        assert set(again.selected) >= result.chosen and again.missing == result.missing


def test_someone_who_is_missed_although_there_is_a_way():
    """The photo with four people is chosen first, and then one place is left for 5 and 6."""
    photos = [photo('1234', 50, 1, 2, 3, 4), photo('135', 50, 1, 3, 5), photo('246', 50, 2, 4, 6)]
    assert choose(photos, 3).missing == {}
    assert list(choose(photos, 2).missing.values()) == [NO_PLACE]


@pytest.mark.parametrize('each', [1, 2, 3, 10])
def test_the_order_of_the_photos_does_not_matter(each):
    rng = random.Random(1)
    photos = [Photo(f'{i:03}', rng.gauss(55, 9), f'{i}', True, False,
                    {p: rng.choice((SOFT, SHARP)) for p in rng.sample(range(12), rng.randint(0, 4))})
              for i in range(80)]
    first = choose(photos, 20, each)
    for _ in range(5):
        rng.shuffle(photos)
        assert choose(photos, 20, each) == first


@pytest.mark.parametrize('each', [2, 10])
def test_a_large_folder_is_fast(each):
    rng = random.Random(1)
    photos = [Photo(f'{i}', rng.gauss(55, 8), f'{i - i % 3}' if i % 5 else f'{i}', i % 3 == 0,
                    i % 17 == 1, {p: rng.uniform(5, 90) for p in rng.sample(range(60), i % 6)})
              for i in range(1000)]
    start = time.perf_counter()
    result = choose(photos, 50, each)
    assert time.perf_counter() - start < 1               # 0.03 s; much more on a busy computer
    assert result.missing == {} and len(result.selected) == 50


# -------------------------------------------------------- how many appear that often

def test_similar_photos_count_once():
    result = choose([*burst('zoe'), *several_of('ann')], 9, each=2)
    assert (result.covered, result.reached) == (2, 1)


def test_two_chosen_photos_of_a_burst_count_once():
    """Both are needed, for bob and for cat. Ann is in both."""
    photos = [photo('b', 80, 'ann', 'bob', group='g'),
              photo('c', 60, 'ann', 'cat', group='g', standard=False)]
    result = choose(photos, 2, each=2)
    assert result.selected == ['b', 'c'] and (result.covered, result.reached) == (3, 0)
    assert choose(photos, 2, each=1).reached == 3


def test_a_face_that_is_not_sharp_enough_does_not_count():
    photos = [photo('sharp', 50, 'ann'), photo('soft', 60, ann=SOFT)]
    result = choose(photos, 2, each=2)
    assert len(result.selected) == 2 and (result.covered, result.reached) == (1, 0)


def test_a_removed_photo_lowers_the_number():
    result = choose(several_of('ann', 'bob', count=2), 4, each=2)
    assert (result.covered, result.reached) == (2, 2)
    less = result.without({'ann0'})
    assert (less.covered, less.reached, less.missing) == (2, 1, {})
    less = less.without({'ann1'})
    assert (less.covered, less.reached, less.missing) == (1, 1, {'ann': REMOVED})


def test_nobody_appears_that_often():
    assert choose(scenery(3), 2, each=3).reached == 0


# ----------------------------------------------------------------- the reasons for photos

def reasons(photos, top, **others):
    """{name: its Decision} for photos that are `standard` if they represent their group."""
    result = choose(photos, top)
    best = {p.group: p.name for p in photos if p.standard}
    scores = [PhotoScoreV3(p.name, p.name, *[p.score] * 5) for p in photos if p.standard]
    return {d.name: d for d in decide.select(
        [p.name for p in photos], others, {}, {p.name: best.get(p.group, p.name) for p in photos},
        scores, Settings(top=top), result)}


def test_the_reasons():
    photos = [photo('view0', 90), photo('view1', 80), photo('view2', 70), photo('view3', 20),
              photo('ann1', 30, 'ann'), photo('bob1', 60, bob=SOFTER, group='bob1'),
              photo('bob2', 10, bob=SOFT, standard=False)]
    found = reasons(photos, 3, bob2='blurry')
    assert {n: (d.reason, d.detail) for n, d in found.items()} == {
        'view0': ('selected', ''), 'view1': ('made room', ''), 'view2': ('made room', ''),
        'view3': ('below top', ''), 'ann1': ('selected', decide.FOR_COVERAGE),
        'bob1': ('below top', ''), 'bob2': ('selected', decide.WITH_BLURRED_FACE)}
    assert [found[n].rank for n in ('view0', 'ann1', 'bob2')] == [1, 2, 3]
    assert {d.reason for d in found.values()} <= set(decide.REASONS)


def test_the_reasons_if_another_photo_represents_a_group():
    group = [photo('best', 90, 'ann', group='g'), photo('all', 50, 'ann', 'bob', group='g',
                                                        standard=False),
             photo('third', 40, group='g', standard=False)]
    found = reasons(group, 2)
    assert found['all'].reason == 'selected' and found['best'].reason == 'made room'
    assert {found[n].represented_by for n in ('best', 'third')} == {'all'}
    assert found['third'].reason == 'similar'
    # The standard selection has no place for the group here.
    found = reasons([*scenery(1), photo('best', 60, group='g'),
                     photo('ann', 50, 'ann', group='g', standard=False)], 1)
    assert (found['best'].reason, found['best'].represented_by) == ('similar', 'ann')


def test_two_photos_of_a_group_and_the_others():
    photos = [photo('ann', 80, 'ann', group='g'), photo('bob', 60, 'bob', group='g', standard=False),
              photo('third', 40, group='g', standard=False)]
    found = reasons(photos, 2)
    assert found['third'].represented_by == 'ann'
    assert found['bob'].represented_by is None


def test_nothing_but_the_reasons_is_in_a_decision():
    """So neither the output nor the saved record says who is in a photo."""
    assert [f for f in decide.Decision.__dataclass_fields__] == [
        'name', 'reason', 'detail', 'rank', 'represented_by']


# ----------------------------------------------------------- what the user left out

@pytest.mark.parametrize('settings, marks, blurry, expected', [
    ({}, {}, {'3.jpg'}, set()),
    ({}, {'1.jpg': 'blurry', '2.jpg': 'soft'}, {'1.jpg'}, {'1.jpg'}),
    ({'type': 'jpg'}, {}, {'3.jpg', '1.cr2'}, {'1.cr2', '2.cr2'}),
    ({'pairs': 'raw'}, {}, {'3.jpg'}, {'1.jpg', '2.jpg'}),
    ({'pairs': 'jpg'}, {}, {'1.jpg', '1.cr2'}, {'1.cr2', '2.cr2'}),
    # The half that can be selected stays, whatever the setting.
    ({'pairs': 'jpg'}, {}, {'1.jpg'}, {'1.jpg', '2.cr2'}),
    ({'pairs': 'jpg'}, {'1.jpg': 'blurry'}, {'1.jpg', '1.cr2'}, {'1.jpg', '2.cr2'})])
def test_photos_that_the_user_left_out_and_not_only_cull(settings, marks, blurry, expected):
    names = ['1.cr2', '1.jpg', '2.cr2', '2.jpg', '3.jpg']
    assert decide.left_out(names, [n for n in names if n not in blurry], marks,
                           Settings(**settings)) == expected


def test_the_half_of_a_pair_that_is_ranked_is_not_left_out():
    """Dedup kept the RAW of each pair, and then the setting was changed to JPG."""
    names = ['1.cr2', '1.jpg', '2.cr2', '2.jpg']
    settings = Settings(pairs='jpg')
    assert decide.left_out(names, names, {}, settings) == {'1.cr2', '2.cr2'}
    ranked = ['1.cr2', '2.cr2']
    assert decide.left_out(names, names, {}, settings, ranked) == {'1.jpg', '2.jpg'}
    # A ranked half that is marked blurry afterwards makes room for the other one.
    assert decide.left_out(names, names, {'1.cr2': 'blurry'}, settings, ranked) == {
        '1.cr2', '2.jpg'}


# --------------------------------------------------------------------- ignored people

def with_ignored(photos, top, *ignored, left_out=()):
    """(the Coverage without the people in `ignored`, who the others are) for {name: (score,
    {who: how sharp the face is})}, as the page and the command line make it."""
    found = {name: [a_face(who) for who in shown] for name, (_, shown) in photos.items()}
    marks = {name: {n for n, who in enumerate(shown) if who in ignored}
             for name, (_, shown) in photos.items()}
    result, people, _ = with_everyone(
        [PhotoScoreV3(name, name, *[score] * 5) for name, (score, _) in photos.items()], [],
        DEFAULT_WEIGHTS, top, 2, {}, set(left_out), found,
        {name: list(shown.values()) for name, (_, shown) in photos.items()}, 0.4, marks)
    return result, [next(who for who in photos[person[0].photo][1]
                         if (a_face(who).vector == person[0].vector).all()) for person in people]


CLEAR, UNCLEAR = 300, 20                     # the limit for faces is 150
VIEWS = {f'view{i}': (90 - i, {}) for i in range(3)}


def test_an_ignored_person_alone_in_a_weak_photo():
    photos = {**VIEWS, 'ann': (30, {'ann': CLEAR}), 'zoe': (20, {'zoe': CLEAR})}
    result, _ = with_ignored(photos, 3)
    assert result.selected == ['view0', 'ann', 'zoe'] and result.ignored == 0
    result, who = with_ignored(photos, 3, 'zoe')
    assert result.selected == ['view0', 'view1', 'ann'] and who == ['ann']
    assert (result.people, result.covered, result.missing, result.ignored) == (1, 1, {}, 1)


def test_an_ignored_person_together_with_someone_who_counts():
    photos = {**VIEWS, 'both': (30, {'zoe': CLEAR, 'ann': CLEAR}), 'ann': (20, {'ann': CLEAR})}
    result, _ = with_ignored(photos, 1, 'zoe')
    assert result.selected == ['both'] and result.missing == {} and result.ignored == 1


def test_an_ignored_person_in_one_of_the_best_photos():
    """It fills a place with its own score, also if they are in many of them."""
    photos = {**{f'zoe{i}': (90 - i, {'zoe': CLEAR}) for i in range(4)}, 'view': (86.5, {}),
              'ann': (30, {'ann': CLEAR})}
    result, _ = with_ignored(photos, 5, 'zoe')
    assert result.selected == ['zoe0', 'zoe1', 'zoe2', 'zoe3', 'ann']
    assert result.chosen == {'ann'} and result.made_room == {'view'}
    # If they count, the view is preferred to one more photo of them.
    assert 'view' in with_ignored(photos, 5)[0].selected


def test_an_ignored_person_is_never_missing_or_the_reason_for_a_label():
    photos = {**VIEWS, 'zoe1': (30, {'zoe': UNCLEAR}), 'zoe2': (20, {'zoe': UNCLEAR}),
              'max': (10, {'max': UNCLEAR}), 'eve': (10, {'eve': CLEAR}),
              'ann': (30, {'ann': CLEAR}), 'bob': (20, {'bob': UNCLEAR})}
    result, who = with_ignored(photos, 9, left_out=['eve'])
    assert result.blurred and {who[person] for person in result.missing} == {'max', 'eve', 'bob'}
    result, who = with_ignored(photos, 9, 'zoe', 'max', 'eve', left_out=['eve'])
    assert result.blurred == set() and result.ignored == 3
    assert {who[person]: why for person, why in result.missing.items()} == {'bob': BLURRED}


def test_everyone_is_ignored():
    photos = {**VIEWS, 'ann': (30, {'ann': CLEAR}), 'zoe': (89.5, {'zoe': CLEAR})}
    result, who = with_ignored(photos, 3, 'ann', 'zoe')
    assert result.selected == ['view0', 'zoe', 'view1'] and who == []
    assert (result.people, result.ignored, result.missing) == (0, 2, {})
    assert result.chosen == result.made_room == set()
