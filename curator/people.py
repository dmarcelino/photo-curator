"""Grouping faces into anonymous people, for the People view and the selection.

Compares numbers only: it opens no file and doesn't know which model they come
from. When in doubt, one person becomes two groups, and not two people one.
"""

from dataclasses import dataclass

import numpy as np

_NEVER = -np.inf


@dataclass(frozen=True)
class Sample:
    """A face to be grouped."""
    photo: str
    number: int                 # tells the faces of a photo apart
    pixels: int
    vector: np.ndarray          # of length 1


def grouped(samples, alike, smallest):
    """(people, small): a list of Samples for each person, those in the most photos
    first, and a list of the faces under `smallest` pixels, which aren't compared.

    The most similar two groups are merged until none are `alike` enough. How
    similar they are is the average over all pairs of their faces, so a chain of
    similar faces doesn't join two people. Nobody is in a photo twice. The result
    doesn't depend on the order of `samples`."""
    samples = sorted(samples, key=lambda s: (s.photo, s.number))
    small = [s for s in samples if s.pixels < smallest]
    large = [s for s in samples if s.pixels >= smallest]
    people = [[large[i] for i in members] for members in _merge(large, alike)]
    # Each group has one face per photo. Equal ones stay in the order of their first photo.
    return sorted(people, key=len, reverse=True), small


def everyone(faces, alike, smallest):
    """(people, partly, small) for {photo: its faces}: the people as in grouped(), the
    faces that are only partly visible, and the small ones.

    Models can take what is left of a face for somebody else, so a group of only
    such faces isn't another person."""
    people, small = grouped([Sample(photo, number, face.pixels, face.vector)
                             for photo, those in faces.items()
                             for number, face in enumerate(those)], alike, smallest)

    def partly_visible(person):
        return all(faces[s.photo][s.number].cut_off for s in person)
    return ([person for person in people if not partly_visible(person)],
            [s for person in people if partly_visible(person) for s in person], small)


def without_ignored(people, ignored):
    """(those who count, those whom the user ignores), both in the order of `people`, for
    {photo: the numbers of its ignored faces}.

    One face that isn't ignored is enough to count. So if a loose limit joins somebody who
    matters with an ignored stranger, nobody silently disappears."""
    def is_ignored(person):
        return all(s.number in ignored.get(s.photo, ()) for s in person)
    return ([person for person in people if not is_ignored(person)],
            [person for person in people if is_ignored(person)])


def best_first(people, scores):
    """The same people, each with the faces of the best photos first, for {photo: its score}:
    a higher one is better. Faces of photos with equal scores, and behind them those of photos
    without one, keep their order."""
    def place(sample):
        return (sample.photo not in scores, -scores.get(sample.photo, 0))
    return [sorted(person, key=place) for person in people]


def oldest_first(people, taken):
    """The same people, each with the faces of the oldest photos first, for {photo: when it was
    taken, as text that sorts, or None}. Faces of photos that were taken at the same time, and
    behind them those of photos without a date, keep their order."""
    def place(sample):
        when = taken.get(sample.photo)
        return (when is None, when or '')
    return [sorted(person, key=place) for person in people]


def _merge(samples, alike):
    """Lists of positions in `samples`, in the order of their first one."""
    if not samples:
        return []
    count = len(samples)
    vectors = np.stack([s.vector for s in samples]).astype(np.float32)
    similar = vectors @ vectors.T
    _, photos = np.unique([s.photo for s in samples], return_inverse=True)
    for start in range(count):           # row by row, which needs no second table
        similar[start, photos == photos[start]] = _NEVER

    # A group has the position of its first face. For each, its most similar partner
    # is remembered, so that a merge doesn't have to search everything again. Of equal
    # ones, the first counts.
    members = [[i] for i in range(count)]
    partner = similar.argmax(axis=1)
    best = similar[np.arange(count), partner]
    while True:
        a = int(best.argmax())
        if not best[a] >= alike:
            return [m for m in members if m]
        a, b = sorted((a, int(partner[a])))
        size_a, size_b = len(members[a]), len(members[b])
        together = (size_a * similar[a] + size_b * similar[b]) / (size_a + size_b)
        members[a], members[b] = sorted(members[a] + members[b]), []
        similar[a] = similar[:, a] = together
        similar[b] = similar[:, b] = _NEVER
        best[b] = _NEVER

        # Those whose partner was one of the two have to look for a new one.
        again = np.flatnonzero(((partner == a) | (partner == b)) & (best > _NEVER))
        again = np.union1d(again, [a])
        partner[again] = similar[again].argmax(axis=1)
        best[again] = similar[again, partner[again]]
        # An average is never above both its parts, except by rounding.
        closer = (together > best) | ((together == best) & (a < partner))
        closer[[a, b]] = False
        partner[closer], best[closer] = a, together[closer]
