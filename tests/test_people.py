"""Grouping faces into people, with prepared vectors."""

import random

import numpy as np
import pytest

from curator.people import Sample, best_first, grouped, oldest_first, without_ignored


def at(*degrees, length=8):
    """A vector for each angle. The similarity of two is the cosine of the difference."""
    return [np.array([np.cos(np.deg2rad(d)), np.sin(np.deg2rad(d))] + [0] * (length - 2),
                     np.float32) for d in degrees]


def sample(photo, vector, number=0, pixels=100):
    return Sample(photo, number, pixels, vector)


def groups(samples, alike=0.4, smallest=40):
    """The people as lists of 'photo/number', and the small faces."""
    people, small = grouped(samples, alike, smallest)
    return ([[f'{s.photo}/{s.number}' for s in person] for person in people],
            [f'{s.photo}/{s.number}' for s in small])


def test_one_person_in_several_photos():
    a, b, c, other = at(0, 10, 20, 120)
    samples = [sample('1', a), sample('2', b), sample('3', c), sample('3', other, 1)]
    assert groups(samples) == ([['1/0', '2/0', '3/0'], ['3/1']], [])


def test_similar_faces_in_one_photo_are_two_people():
    a, b, c = at(0, 1, 2)
    assert groups([sample('1', a), sample('1', b, 1)]) == ([['1/0'], ['1/1']], [])
    # Also if a face in another photo is like both.
    assert groups([sample('1', a), sample('1', b, 1), sample('2', c)]) == (
        [['1/1', '2/0'], ['1/0']], [])


def test_groups_that_share_a_photo_are_not_merged():
    first, second = at(0, 0), at(20, 20)
    samples = [sample('1', first[0]), sample('2', first[1]),
               sample('2', second[0], 1), sample('3', second[1])]
    assert groups(samples) == ([['1/0', '2/0'], ['2/1', '3/0']], [])


def test_a_chain_is_not_one_person():
    """1-2 and 2-3 are alike, 1-3 are not, and neither is the average with 1+2."""
    a, b, c = at(0, 60, 125)
    assert groups([sample('1', a), sample('2', b), sample('3', c)]) == ([['1/0', '2/0'], ['3/0']], [])
    # So the limit is for the average: cos 65° and cos 125° give -0.08.
    assert len(groups([sample('1', a), sample('2', b), sample('3', c)], alike=-0.09)[0]) == 1
    assert len(groups([sample('1', a), sample('2', b), sample('3', c)], alike=-0.07)[0]) == 2


def test_no_face_and_a_single_face():
    assert groups([]) == ([], [])
    assert groups([sample('1', at(0)[0])]) == ([['1/0']], [])


def test_small_faces_are_left_out():
    a, b, c = at(0, 0, 0)
    samples = [sample('1', a, pixels=39), sample('2', b, pixels=40), sample('3', c)]
    assert groups(samples) == ([['2/0', '3/0']], ['1/0'])
    assert groups([sample('1', a, pixels=39)]) == ([], ['1/0'])


def test_equal_similarities_follow_the_names():
    """b is exactly as similar to a as to c, and both are in photo 1."""
    a, b, c = at(-30, 0, 30)
    assert groups([sample('1', a), sample('1', c, 1), sample('2', b)])[0] == [['1/0', '2/0'], ['1/1']]
    assert groups([sample('1', c), sample('1', a, 1), sample('2', b)])[0] == [['1/0', '2/0'], ['1/1']]


def test_the_people_in_the_most_photos_come_first():
    a, b, c = at(0, 90, 180)
    samples = [sample('1', a), sample('2', b), sample('3', b), sample('4', c), sample('5', c)]
    assert groups(samples)[0] == [['2/0', '3/0'], ['4/0', '5/0'], ['1/0']]


@pytest.mark.parametrize('length', [2, 128, 512])
def test_any_length_of_vector(length):
    a, b, c = at(0, 5, 100, length=length)
    assert groups([sample('1', a), sample('2', b), sample('3', c)])[0] == [['1/0', '2/0'], ['3/0']]


def faces_of_people(people, photos, spread, seed=1, length=128):
    rng = np.random.default_rng(seed)
    centres, samples = rng.normal(size=(people, length)), []
    for p in range(photos):
        for number, who in enumerate(rng.choice(people, min(4, people), replace=False)):
            vector = centres[who] + spread * rng.normal(size=length)
            samples.append(Sample(f'{p:05d}', number, int(rng.integers(20, 300)),
                                  (vector / np.linalg.norm(vector)).astype(np.float32)))
    return samples


@pytest.mark.parametrize('spread', [0.5, 1.2])
def test_the_order_of_the_input_does_not_matter(spread):
    samples = faces_of_people(people=12, photos=60, spread=spread)
    expected = groups(samples)
    for seed in range(3):
        mixed = samples[:]
        random.Random(seed).shuffle(mixed)
        assert groups(mixed) == expected


@pytest.mark.parametrize('spread', [0.8, 1.2, 1.6])
def test_the_same_as_the_plain_calculation(spread):
    """Remembering partners and averages is only faster than starting over each time."""
    samples = [s for s in faces_of_people(8, 25, spread, seed=3) if s.pixels >= 40]
    vectors, people = np.stack([s.vector for s in samples]).astype(float), [[i] for i in range(len(samples))]
    while True:
        best = (0.4, None)
        for i, a in enumerate(people):
            for j, b in enumerate(people[:i]):
                if not {samples[k].photo for k in a} & {samples[k].photo for k in b}:
                    average = (vectors[a] @ vectors[b].T).mean()
                    if average > best[0]:
                        best = (average, (i, j))
        if best[1] is None:
            break
        i, j = best[1]
        people[j] += people.pop(i)
    expected = {frozenset((samples[k].photo, samples[k].number) for k in p) for p in people}
    found, _ = grouped(samples, 0.4, 40)
    assert {frozenset((s.photo, s.number) for s in p) for p in found} == expected
    assert 1 < len(expected) < len(samples)


# --------------------------------------------------------------------- ignored people

def divided(samples, ignored, alike=0.4):
    """Those who count and those who are ignored, as lists of 'photo/number'."""
    people, _ = grouped(samples, alike, 40)
    return tuple([[f'{s.photo}/{s.number}' for s in person] for person in some]
                 for some in without_ignored(people, ignored))


def test_a_person_is_ignored_if_all_their_faces_are():
    a, b, c = at(0, 10, 120)
    samples = [sample('1', a), sample('2', b), sample('2', c, 1), sample('3', c)]
    both = [['1/0', '2/0'], ['2/1', '3/0']]
    assert divided(samples, {}) == (both, [])
    assert divided(samples, {'1': {0}}) == (both, [])                       # some
    assert divided(samples, {'1': {0}, '2': {1}}) == (both, [])             # some of each
    assert divided(samples, {'1': {0}, '2': {0}}) == (both[1:], both[:1])   # all
    assert divided(samples, {'1': {0}, '2': {0, 1}, '3': {0}}) == ([], both)
    assert divided(samples, {'1': {1}, '9': {0}}) == (both, [])             # no such face
    assert divided([], {'1': {0}}) == ([], [])


def test_ignored_people_when_the_limit_changes():
    a, b = at(0, 60)                     # 0.5 alike
    samples, all_faces = [sample('1', a), sample('2', b)], {'1': {0}, '2': {0}}
    together, apart = [['1/0', '2/0']], [['1/0'], ['2/0']]
    assert divided(samples, all_faces, 0.4) == ([], together)
    assert divided(samples, all_faces, 0.6) == ([], apart)          # the row splits
    # One of them was ignored alone: together they count, and apart again only the other.
    assert divided(samples, {'1': {0}}, 0.6) == (apart[1:], apart[:1])
    assert divided(samples, {'1': {0}}, 0.4) == (together, [])


def test_a_new_face_joins_an_ignored_person():
    a, b, c = at(0, 5, 10)
    samples, ignored = [sample('1', a), sample('2', b)], {'1': {0}, '2': {0}}
    assert divided(samples, ignored) == ([], [['1/0', '2/0']])
    assert divided([*samples, sample('3', c)], ignored) == ([['1/0', '2/0', '3/0']], [])


def test_the_faces_of_the_best_photos_come_first():
    a, b, c, d, other = at(0, 5, 10, 15, 120)
    people, _ = grouped([sample('1', a), sample('2', b), sample('3', c), sample('4', d),
                         sample('4', other, 1)], 0.4, 40)

    def order(scores):
        return [[f'{s.photo}/{s.number}' for s in person] for person in best_first(people, scores)]
    assert order({}) == [['1/0', '2/0', '3/0', '4/0'], ['4/1']]
    assert order({'1': 10, '2': 30, '3': 20, '4': 40}) == [['4/0', '2/0', '3/0', '1/0'], ['4/1']]
    # Equal scores keep their order, and a photo without a score comes last, also after a
    # score below zero.
    assert order({'1': 5, '2': 5, '4': -1}) == [['1/0', '2/0', '4/0', '3/0'], ['4/1']]
    assert [len(person) for person in people] == [4, 1]       # the people themselves stay


def test_the_faces_of_the_oldest_photos_come_first():
    a, b, c, d, other = at(0, 5, 10, 15, 120)
    people, _ = grouped([sample('1', a), sample('2', b), sample('3', c), sample('4', d),
                         sample('4', other, 1)], 0.4, 40)

    def order(taken):
        return [[f'{s.photo}/{s.number}' for s in person]
                for person in oldest_first(people, taken)]
    assert order({}) == [['1/0', '2/0', '3/0', '4/0'], ['4/1']]
    assert order({'1': '2024-06-04T10:00:00', '2': '2024-06-02T10:00:00',
                  '3': '2024-06-03T10:00:00', '4': '2024-06-01T10:00:00'}) == [
        ['4/0', '2/0', '3/0', '1/0'], ['4/1']]
    # Photos taken in the same second keep their order, and one without a date comes last,
    # whether the app knows that it has none or never read it.
    assert order({'1': None, '2': '2024-06-02T10:00:00', '4': '2024-06-02T10:00:00'}) == [
        ['2/0', '4/0', '1/0', '3/0'], ['4/1']]
    assert [len(person) for person in people] == [4, 1]       # the people themselves stay
