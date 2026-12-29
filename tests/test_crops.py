"""The rules for crops, with values only."""

import numpy as np
import pytest

from curator import crops
from curator.faces import Face

SIZE = (6000, 4000)


def person(x, top=0.3, height=0.5, face=0.06, pixels=None, turned=0.0, width=None, size=SIZE):
    """(face, body) of someone who stands in the middle of `x`. The face is a part of the
    height of the photo, and `turned` says where the nose is between the eyes."""
    w = face * size[1] / size[0]
    left, eyes, nose = x - w / 2, top + 0.4 * face, x + turned * 0.4 * w
    found = Face(box=(left, top, w, face), pixels=pixels or round(w * size[0]), confidence=0.9,
                 landmarks=(x - 0.2 * w, eyes, x + 0.2 * w, eyes, nose, eyes + 0.2 * face,
                            x - 0.1 * w, eyes + 0.4 * face, x + 0.1 * w, eyes + 0.4 * face),
                 vector=np.zeros(4, np.float32))
    width = width or 2.5 * w
    return found, (x - width / 2, top, width, height)


def suggest(*people, others=(), size=SIZE):
    """{kind: Crop} for people with a face, and `others`, who are bodies without one."""
    found = crops.suggestions([f for f, _ in people], [b for _, b in people] + list(others),
                              size, 40)
    assert len({c.kind for c in found}) == len(found)
    return {c.kind: c for c in found}


def edges(box):
    return box[0], box[1], box[0] + box[2], box[1] + box[3]


def visible(box):
    left, top, right, bottom = np.clip(edges(box), 0, 1)
    return left, top, right - left, bottom - top


def contains(crop, box):
    (left, top, right, bottom), (l, t, r, b) = edges(crop.box), edges(box)
    return left <= l + 1e-9 and top <= t + 1e-9 and right >= r - 1e-9 and bottom >= b - 1e-9


def is_apart(crop, box):
    (left, top, right, bottom), (l, t, r, b) = edges(crop.box), edges(box)
    return left >= r - 1e-9 or top >= b - 1e-9 or right <= l + 1e-9 or bottom <= t + 1e-9


# ------------------------------------------------------------------------ which photos

@pytest.mark.parametrize('people, count', [
    ([person(0.4), person(0.5)], 2),
    ([person(0.5, face=0.079)], 1),
    ([person(0.5, face=0.08)], 0),
    ([person(0.5, face=0.2)], 0),                                   # a portrait
    ([person(0.2), person(0.5), person(0.8)], 0),                   # a wide group
    ([person(0.5), person(0.1, face=0.031), person(0.9, face=0.029)], 2),
    ([person(0.5), person(0.05, face=0.02), person(0.95, face=0.02)], 1),
    ([person(0.5), person(0.5, face=0.2, pixels=39)], 1),           # too small to compare
    ([person(0.5, pixels=39)], 0),
    ([], 0),
], ids=['two', 'just far enough', 'just too close', 'portrait', 'wide group', 'half as tall',
        'others far apart', 'an uncertain face', 'only small faces', 'nobody'])
def test_which_photos(people, count):
    assert len(crops.main_people([f for f, _ in people], 40)) == count


def test_other_photos_have_no_suggestion():
    assert suggest(person(0.5, face=0.2)) == suggest() == {}
    assert suggest(person(0.2), person(0.8)) == {}


# ------------------------------------------------------------------ in the same shape

@pytest.mark.parametrize('height, zoom', [
    # With 5% of the crop above and 3% below, this is what just fits.
    (0.92 / 1.4 - 0.01, 1.4), (0.92 / 1.35 - 0.01, 1.35), (0.92 / 1.3 - 0.01, 1.3),
    (0.92 / 1.25 - 0.01, 1.25), (0.92 / 1.2 - 0.01, 1.2), (0.92 / 1.2 + 0.01, None)])
def test_the_closest_zoom_that_fits(height, zoom):
    found = suggest(person(0.5, top=0.12, height=height)).get('same')
    assert (found and found.zoom) == zoom
    if found:
        assert found.box[2:] == (1 / zoom, 1 / zoom)
        assert contains(found, person(0.5, top=0.12, height=height)[1])


@pytest.mark.parametrize('size', [(6000, 4000), (4000, 6000), (4000, 4000)])
def test_it_has_the_shape_of_the_photo(size):
    left, top, right, bottom = crops.pixels(suggest(person(0.5, size=size), size=size)['same'].box,
                                            *size)
    assert (right - left) / (bottom - top) == pytest.approx(size[0] / size[1], abs=0.002)


def test_a_body_that_was_not_found():
    (face, body), (other, _) = person(0.45), person(0.55)
    assert crops.suggestions([face], [body], SIZE, 40)
    assert crops.suggestions([face], [], SIZE, 40) == []
    assert crops.suggestions([face, other], [body], SIZE, 40) == []
    # One box around two people isn't enough for both of them.
    assert crops.suggestions([face, other], [(0.4, 0.3, 0.2, 0.5)], SIZE, 40) == []


def test_each_face_gets_a_body_of_its_own():
    """The smaller box fits both faces, and the larger one only the first."""
    (face, _), (other, _) = person(0.48), person(0.52)
    boxes = [(0.46, 0.3, 0.08, 0.4), (0.40, 0.3, 0.11, 0.5)]
    for those in ([face, other], [other, face]):
        for crop in crops.suggestions(those, boxes, SIZE, 40):
            assert all(contains(crop, box) for box in boxes)
        assert crops.suggestions(those, boxes, SIZE, 40)


@pytest.mark.parametrize('body, edge', [
    ((0.45, 0.45, 0.1, 0.55), 3), ((0.0, 0.3, 0.12, 0.5), 0), ((0.88, 0.3, 0.12, 0.5), 2),
    ((0.45, 0.46, 0.1, 0.53), 3)], ids=['legs', 'left', 'right', 'almost at the edge'])
def test_a_body_that_the_photo_cuts_off(body, edge):
    face, _ = person(body[0] + body[2] / 2, top=body[1])
    found = crops.suggestions([face], [body], SIZE, 40)
    assert {c.kind for c in found} == {'same', 'vertical'}
    for crop in found:
        assert edges(crop.box)[edge] == pytest.approx((0, 0, 1, 1)[edge], abs=1e-9)
        assert contains(crop, body)


def test_someone_who_would_be_cut():
    someone, wide = person(0.5), (0.02, 0.6, 0.96, 0.2)
    assert suggest(someone, others=[(0.02, 0.6, 0.05, 0.2)])['same'].zoom == 1.4
    assert suggest(someone, others=[wide]) == {}


def test_someone_who_is_not_a_main_person_is_in_it_or_not():
    someone = person(0.5)
    for x in np.linspace(0.0, 0.94, 48):
        other = (x, 0.35, 0.06, 0.4)
        for crop in suggest(someone, others=[other]).values():
            assert contains(crop, other) or is_apart(crop, other)


def test_a_smaller_face_stays_in_the_photo():
    """Of a child in the background, whose body was not found."""
    child, _ = person(0.9, face=0.025, pixels=66)
    crop = suggest(person(0.5))['same']
    assert not contains(crop, child.box)
    (crop,) = crops.suggestions([person(0.5)[0], child], [person(0.5)[1]], SIZE, 40)
    assert crop.kind == 'same' and contains(crop, child.box)


def test_space_in_the_direction_in_which_people_look():
    def place(turned):
        return (0.5 - suggest(person(0.5, turned=turned))['same'].box[0]) * 1.4
    assert place(0) == place(0.2 * 0.4) == pytest.approx(0.5, abs=0.01)
    assert place(0.4) == pytest.approx(0.38, abs=0.01)           # looks right
    assert place(-0.4) == pytest.approx(0.62, abs=0.01)


@pytest.mark.parametrize('x, expected', [(0.5, 0.5), (0.4, 0.4), (0.25, 1 / 3), (0.75, 2 / 3)])
def test_where_people_are(x, expected):
    crop = suggest(person(x))['same']
    assert (x - crop.box[0]) * 1.4 == pytest.approx(expected, abs=0.01)
    assert 0.24 <= (0.33 - crop.box[1]) * 1.4 <= 0.43


@pytest.mark.parametrize('width, zoom', [
    (2868, 1.4), (2866, 1.35), (2458, 1.2), (2456, None)])
def test_the_smallest_size(width, zoom):
    size = width, round(width * 2 / 3)
    found = suggest(person(0.5, face=0.07, pixels=60), size=size)
    assert (found and found['same'].zoom or None) == zoom
    if found:
        left, _, right, _ = crops.pixels(found['same'].box, *size)
        assert right - left >= 2048
    assert 'vertical' not in found                    # it would have the height of the photo


# ---------------------------------------------------------------------------- vertical

def middle(crop):
    return crop.box[0] + crop.box[2] / 2


def test_both_shapes():
    found = suggest(person(0.5))
    assert (found['same'].zoom, found['vertical'].zoom) == (1.4, 1.2)
    left, top, right, bottom = crops.pixels(found['vertical'].box, *SIZE)
    assert (right - left) / (bottom - top) == pytest.approx(2 / 3, abs=0.001)
    assert bottom - top == pytest.approx(4000 / 1.2, abs=1) and middle(found['vertical']) == 0.5


def test_only_vertical():
    found = suggest(person(0.5), others=[(0.0, 0.4, 0.3, 0.3), (0.7, 0.4, 0.3, 0.3)])
    assert set(found) == {'vertical'}


@pytest.mark.parametrize('height, zoom', [(0.75, 1.2), (0.8, 1.1), (0.88, 1.0), (0.93, 1.0)])
def test_less_room_in_a_vertical_one(height, zoom):
    crop = suggest(person(0.5, top=0.04, height=height))['vertical']
    assert crop.zoom == zoom and contains(crop, person(0.5, top=0.04, height=height)[1])


@pytest.mark.parametrize('size', [(4000, 6000), (4000, 4000)])
def test_a_photo_that_is_not_horizontal(size):
    assert set(suggest(person(0.5, size=size), size=size)) == {'same'}


def test_a_neighbour_without_a_face():
    main, neighbour = person(0.45), (0.51, 0.32, 0.1, 0.48)
    crop = suggest(main, others=[neighbour])['vertical']
    assert contains(crop, main[1]) and contains(crop, neighbour)
    assert middle(crop) == pytest.approx((main[1][0] + 0.61) / 2, abs=0.005)
    assert crop.box[0] + crop.box[2] - 0.61 >= 0.04 * crop.box[2]


@pytest.mark.parametrize('other', [
    (0.51, 0.55, 0.1, 0.25), (0.56, 0.32, 0.1, 0.48), (0.51, 0.65, 0.1, 0.32)],
    ids=['shorter', 'farther away', 'lower'])
def test_someone_who_is_not_next_to_them(other):
    main = person(0.45)
    crop = suggest(main, others=[other])['vertical']
    assert contains(crop, main[1]) and contains(crop, other) or is_apart(crop, other)
    assert middle(crop) != pytest.approx((main[1][0] + edges(other)[2]) / 2, abs=0.005)


def test_a_neighbour_who_does_not_fit():
    main, neighbour = person(0.5), (0.57, 0.3, 0.4, 0.5)
    crop = suggest(main, others=[neighbour])['vertical']
    assert contains(crop, main[1]) and is_apart(crop, neighbour)


def test_a_neighbour_with_a_face_who_does_not_fit():
    """Nobody whose face can be recognised is left out."""
    main, neighbour = person(0.5), (0.57, 0.3, 0.4, 0.5)
    face, _ = person(0.77, face=0.025, pixels=66)
    found = crops.suggestions([main[0], face], [main[1], neighbour], SIZE, 40)
    assert 'vertical' not in {c.kind for c in found}


def test_a_crowd():
    """Only the first of the row is next to the main person."""
    main, row = person(0.3), [(0.36 + 0.09 * i, 0.3, 0.08, 0.5) for i in range(6)]
    assert crops._next_to([0], [main[1], *row]) == [1]
    crop = suggest(main, others=row)['vertical']
    assert contains(crop, main[1]) and contains(crop, row[0])


def test_vertical_ones_can_be_switched_off(monkeypatch):
    monkeypatch.setattr(crops, 'VERTICAL_ZOOMS', ())
    assert set(suggest(person(0.5))) == {'same'}


# ------------------------------------------------------------------- many arrangements

@pytest.mark.parametrize('seed', range(8))
def test_nobody_is_ever_cut(seed):
    rng, seen = np.random.default_rng(seed), []
    for _ in range(150):
        size = [(6000, 4000), (4000, 6000), (4608, 3456), (5000, 5000), (7000, 3938)][
            rng.integers(5)]
        middle_of_all, people = rng.uniform(0.1, 0.9), []
        for _ in range(rng.integers(1, 4)):
            face, top = rng.uniform(0.03, 0.079), rng.uniform(0.02, 0.5)
            people.append(person(np.clip(middle_of_all + rng.normal(0, 0.1), 0.03, 0.97), top,
                                 min(face * rng.uniform(3, 8), 1 - top), face, 60,
                                 rng.uniform(-0.5, 0.5), size=size))
        others = [(*rng.uniform(0, 0.9, 2), *rng.uniform(0.01, 0.1, 2))
                  for _ in range(rng.integers(0, 4))]
        people = [(f, visible(b)) for f, b in people]
        main = crops.main_people([f for f, _ in people], 40)
        for crop in suggest(*people, others=others, size=size).values():
            seen.append(crop.kind)
            assert all(0 <= v <= 1 + 1e-9 for v in edges(crop.box))
            assert crop.zoom <= (1.2 if crop.kind == 'vertical' else 1.4)
            for face, body in people:
                assert contains(crop, visible(face.box))
                assert contains(crop, body) or face not in main and is_apart(crop, body)
            for other in others:
                assert contains(crop, other) or is_apart(crop, other)
    assert seen.count('same') > 10 and seen.count('vertical') > 5
