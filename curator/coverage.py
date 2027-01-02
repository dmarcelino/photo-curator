"""Choosing photos so that everyone appears.

Decides from values only: it opens no file, and doesn't know how people were
recognised. The steps are described in the README under "People Coverage".
"""

from collections import defaultdict
from dataclasses import dataclass, field, replace

from .decide import weighted_overall, with_places

# How many of 100 points the score of a photo changes at most when the places that
# coverage doesn't need are filled: up if its people appear less often in the
# selection than average, down if more often. 0 switches it off.
BALANCE_APPEARANCES = 5.0

# Why someone isn't covered.
NO_PLACE, BLURRED, LEFT_OUT, UNREADABLE = 'no place', 'blurred', 'left out', 'unreadable'
REMOVED = 'removed'           # from the finished selection, see Coverage.without()


@dataclass(frozen=True)
class Photo:
    name: str
    score: float
    group: str                  # the same for similar photos
    standard: bool              # it can be in the standard selection
    left_out: bool              # by the user, so it is never chosen
    people: dict                # {person: how sharp their face in it is}
    fixed: bool = False         # included by the user, so it is always in the selection


@dataclass
class Coverage:
    """The selection, and who appears in it."""
    selected: list              # names of photos, best score first
    chosen: set                 # those that are in it only so that everyone appears
    blurred: set                # those that stand for someone with a blurred face
    made_room: set              # names that would be in the standard selection
    people: int                 # how many were found, without those who are ignored
    missing: dict               # {person who isn't covered: one of the reasons above}
    ignored: int = 0            # how many others the user ignores
    shows: dict = field(default_factory=dict)    # {selected name: the people it stands for}
    groups: dict = field(default_factory=dict)   # {selected name: the same for similar photos}
    each: int = 1               # in how many photos everyone should appear

    def without(self, names):
        """The same selection without some photos, which nothing replaces."""
        left = [name for name in self.selected if name not in names]
        gone = {person for name in self.selected if name in names
                for person in self.shows.get(name, ())}
        still = {person for name in left for person in self.shows.get(name, ())}
        return replace(self, selected=left, chosen=self.chosen.intersection(left),
                       blurred=self.blurred.intersection(left),
                       missing={**self.missing, **{p: REMOVED for p in gone - still}})

    @property
    def covered(self):
        return self.people - len(self.missing)

    @property
    def reached(self):
        """How many people appear at least as often as they should. Similar photos count once."""
        where = defaultdict(set)
        for name in self.selected:
            for person in self.shows.get(name, ()):
                where[person].add(self.groups[name])
        return sum(len(groups) >= self.each for groups in where.values())


def choose(scores, others, weights, top, each, groups, left_out, people, sharpness,
           sharp_enough, included=()):
    """The Coverage for the scores of the photos that can be in the standard selection,
    and of the `others`.

    each       in how many photos everyone should appear, if possible. At least 1
    groups     {name: something that is the same for similar photos}
    left_out   the names of the photos that the user left out
    people     a list of people.Samples for each person
    sharpness  {name: how sharp each of its faces is}
    included   the names of the photos that the user included. Those of them that can be in
               the standard selection are in every selection"""
    faces = defaultdict(dict)
    for person, samples in enumerate(people):
        for s in samples:
            if s.photo in sharpness:
                faces[s.photo][person] = sharpness[s.photo][s.number]
    photos = [Photo(s.filename, weighted_overall(s, weights), groups.get(s.filename, s.filename),
                    standard, s.filename in left_out, faces.get(s.filename, {}),
                    standard and s.filename in included)
              for those, standard in ((scores, True), (others, False)) for s in those]
    result = cover(photos, top, each, sharp_enough)
    # Someone was recognised, but then none of their photos could be measured completely.
    usable = {person for photo in photos for person in photo.people}
    lost = {person: UNREADABLE for person in range(len(people)) if person not in usable}
    return replace(result, people=result.people + len(lost), missing={**result.missing, **lost})


def cover(photos, top, each, sharp_enough, balance=BALANCE_APPEARANCES):
    """The Coverage of at most `top` of the Photos, or of all that are fixed if those are
    more. It aims to show everyone in `each` photos, which is at least 1. Equal scores keep
    the order of `photos`, as in the standard selection."""
    standard = _standard(photos, top)
    people = _People(photos, sharp_enough)
    if not people.everyone:
        return Coverage(standard, set(), set(), set(), 0, {}, each=each)
    chosen = _best_chosen(photos, people, top, each, balance)

    selected = [photos[i].name for i in
                sorted(chosen.photos, key=lambda i: (-photos[i].score, i))]
    covered = chosen.appearances()[0]
    return Coverage(
        selected=selected, chosen={photos[i].name for i in chosen.for_coverage}.difference(standard),
        blurred=people.blurred.intersection(selected),
        made_room=set(standard).difference(selected), people=len(people.everyone),
        missing={person: people.why_missing(person) for person in people.everyone
                 if not covered >> people.bit[person] & 1},
        shows={photos[i].name: {person for person in people.everyone
                                if people.shown[i] >> people.bit[person] & 1}
               for i in chosen.photos},
        groups={photos[i].name: photos[i].group for i in chosen.photos}, each=each)


def _best_chosen(photos, people, top, each, balance):
    """The complete selection. Keeping photos for a third appearance, or a later one, can take
    away somebody's second one. Not keeping them while someone lacks an earlier appearance
    avoids that, but often shows fewer people that often. So from 3 on, both are made, and the
    better one counts."""
    best = None
    for in_order in (False, True) if each > 2 else (False,):
        chosen = _Chosen(photos, people, top, each, in_order)
        chosen.cover()
        chosen.fill(balance)
        if best is None or chosen.reached() > best.reached():
            best = chosen
        if best.reached() == people.at_most(each):
            break                            # nothing can be better
    return best


def _standard(photos, top):
    """The names of the standard selection, best first."""
    best_first = sorted((p for p in photos if p.standard), key=lambda p: -p.score)
    return [p.name for p in with_places(best_first, top, lambda p: p.fixed)]


# --------------------------------------------------------------------------- #
#  Who can appear where
# --------------------------------------------------------------------------- #
class _People:
    """Sets of people are whole numbers with one bit per person, which makes comparing
    them with every photo fast."""

    def __init__(self, photos, sharp_enough):
        appearances, self._sharp, suitable = defaultdict(set), set(), defaultdict(list)
        for i, photo in enumerate(photos):
            for person, sharpness in photo.people.items():
                appearances[person].add(photo.group)
                if sharpness >= sharp_enough:
                    self._sharp.add(person)
                if not photo.left_out:
                    suitable[person].append((sharpness, i))
        self.everyone = sorted(appearances)
        self.bit = {person: bit for bit, person in enumerate(self.everyone)}
        self._several = {p for p in self.everyone if len(appearances[p]) > 1}
        self.several = sum(1 << self.bit[p] for p in self._several)

        self._groups = [photo.group for photo in photos]
        self.shown = [0] * len(photos)       # whom each photo shows well enough
        self.blurred = set()                 # names of photos with the best of blurred faces
        for person, faces in suitable.items():
            good = [i for sharpness, i in faces if sharpness >= sharp_enough]
            if not good and person in self._several:
                best = min(faces, key=lambda f: (-f[0], -photos[f[1]].score, photos[f[1]].name))
                good = [best[1]]
                self.blurred.add(photos[best[1]].name)
            for i in good:
                self.shown[i] |= 1 << self.bit[person]
        self.possible = 0                    # who can be covered at all
        for shown in self.shown:
            self.possible |= shown

    def why_missing(self, person):
        if self.possible >> self.bit[person] & 1:
            return NO_PLACE
        if person not in self._several and person not in self._sharp:
            return BLURRED
        return LEFT_OUT

    def can_appear(self, each):
        """[who can appear at least once, who at least twice, and so on], up to `each` times, if
        there are enough places."""
        in_group = defaultdict(int)
        for group, shown in zip(self._groups, self.shown):
            in_group[group] |= shown
        return _times(in_group.values(), each)

    def at_most(self, each):
        """What _Chosen.reached() can be at most."""
        return self.reached(self.can_appear(each))

    def reached(self, times):
        """How good a selection is, to compare it with others: how many people it shows at least
        once, as in count(), then how many at least twice, and so on, from what _times() says."""
        return (*self.count(times[0]), *map(_count, times[1:]))

    def count(self, some):
        """(how many of them are in several photos, how many in only one)"""
        return _count(some & self.several), _count(some & ~self.several)


def _count(some):
    return bin(some).count('1')


def _times(groups, most):
    """[who appears at least once, who at least twice, and so on], up to `most` times, from those
    whom each group of similar photos shows."""
    times = [0] * most
    for shown in groups:
        for more in range(most - 1, 0, -1):
            times[more] |= times[more - 1] & shown
        times[0] |= shown
    return times


# --------------------------------------------------------------------------- #
#  The steps
# --------------------------------------------------------------------------- #
class _Chosen:
    """The selection while it is made. Photos are positions in the given list."""

    def __init__(self, photos, people, top, each, in_order):
        """With `in_order`, nobody needs a further appearance while someone who could have the
        one before lacks it. Without, that is only so for the first one."""
        self._photos, self._people, self._top, self._each = photos, people, top, each
        self._in_order = people.can_appear(each) if in_order else None
        self._shown = people.shown
        self.photos = set()
        self.for_coverage = set()            # those of them that steps 1 to 4 chose
        self._in_group = defaultdict(set)    # {group: its chosen photos}
        # Those that the user included are in it from the start, and stay.
        self._fixed = {i for i, photo in enumerate(photos) if photo.fixed}
        for i in sorted(self._fixed):
            self._add(i, for_coverage=False)
        # Those that can be chosen for someone, the best first.
        self._best_first = sorted((i for i, shown in enumerate(self._shown) if shown),
                                  key=lambda i: (-photos[i].score, photos[i].name))

    def _add(self, i, for_coverage=True):
        self.photos.add(i)
        if for_coverage:
            self.for_coverage.add(i)
        self._in_group[self._photos[i].group].add(i)

    def _remove(self, i):
        self.photos.remove(i)
        self.for_coverage.discard(i)
        self._in_group[self._photos[i].group].remove(i)

    def _is_full(self):
        return len(self.photos) >= self._top

    def _of_group(self, i):
        """The chosen photos of the group of a photo."""
        return self._in_group[self._photos[i].group]

    def appearances(self):
        """[who appears at least once, who at least twice, and so on], up to one time more
        than everyone should. Similar photos count once."""
        groups = []
        for those in self._in_group.values():
            shown = 0
            for i in those:
                shown |= self._shown[i]
            groups.append(shown)
        return _times(groups, self._each + 1)

    def reached(self):
        """How good the selection is, as _People.reached() says it."""
        return self._people.reached(self.appearances()[:self._each])

    def _needed_for(self, i, no_longer):
        """Those who lose an appearance without photo i, except the people `no_longer`
        in need of it."""
        shown = self._shown[i]
        for other in self._of_group(i):
            if other != i:
                shown &= ~self._shown[other]
        return shown & ~no_longer

    # ------------------------------------------------------------- steps 1 to 4
    def cover(self):
        """Steps 1 to 4, again as long as tidying up makes room for more people."""
        reached = None
        while True:
            self._once()
            self._similar()
            self._further()
            self._tidy_up()
            now = self.reached()
            if reached is not None and now <= reached:
                return
            reached = now

    def _add_for(self, wanted, from_used_groups=False):
        """Add the photo that shows the most of the `wanted` people. False if none does."""
        if self._is_full():
            return False
        best, most = None, (0, 0)
        for i in self._best_first:
            if i not in self.photos and bool(self._of_group(i)) == from_used_groups:
                count = self._people.count(self._shown[i] & wanted)
                if count > most:
                    best, most = i, count
        if best is None:
            return False
        self._add(best)
        return True

    def _missing(self):
        return self._people.possible & ~self.appearances()[0]

    def _once(self):
        while self._add_for(self._missing()):
            pass

    def _similar(self):
        """For those who are missing because another photo of the group was chosen: take
        a photo with more people instead, or else a second one."""
        while self._missing():
            if not (self._exchange_similar(without_loss=True)
                    or self._add_for(self._missing(), from_used_groups=True)
                    or self._exchange_similar(without_loss=False)):
                return

    def _exchange_similar(self, without_loss):
        once, twice, *_ = self.appearances()
        missing = self._people.possible & ~once
        best, most = None, (0, 0)
        for new in self._best_first:
            gained = self._shown[new] & missing
            if not gained or new in self.photos:
                continue
            for old in sorted(self._of_group(new).difference(self._fixed)):
                lost = self._needed_for(old, no_longer=twice) & ~self._shown[new]
                if without_loss and lost:
                    continue
                gain = tuple(a - b for a, b in zip(self._people.count(gained),
                                                   self._people.count(lost)))
                if gain > most:
                    best, most = (old, new), gain
        if best is None:
            return False
        self._remove(best[0])
        self._add(best[1])
        return True

    def _further(self):
        """A second photo of everyone, then a third one, and so on."""
        for more in range(1, self._each):
            while not self._missing():
                times = self.appearances()
                if not self._add_for(times[more - 1] & ~times[more]):
                    break

    def _tidy_up(self):
        """Drop photos that nobody needs any more, and take better ones for others."""
        while self._drop_one() or self._improve_one():
            pass

    def _needs(self):
        """[(photo chosen for coverage, who needs it)], the worst first. As long as someone
        is missing, nobody needs a second appearance. A second photo of a group is only
        for those who would be missing otherwise."""
        times = self.appearances()
        missing = self._people.possible & ~times[0]
        enough = times[self._each]
        if self._in_order:
            enough = next((more for can, now, more in zip(self._in_order, times, times[1:])
                           if can & ~now), enough)
        return [(i, self._needed_for(i, no_longer=times[1] if missing or len(self._of_group(i)) > 1
                                     else enough))
                for i in sorted(self.for_coverage, key=lambda i: (self._photos[i].score,
                                                                  self._photos[i].name))]

    def _drop_one(self):
        for i, needed in self._needs():
            if not needed:
                self._remove(i)
                return True
        return False

    def _improve_one(self):
        for old, needed in self._needs():
            group, score = self._photos[old].group, self._photos[old].score
            for new in self._best_first:
                if self._photos[new].score <= score:
                    break
                if (needed & ~self._shown[new] == 0 and new not in self.photos
                        and (self._photos[new].group == group or not self._of_group(new))):
                    self._remove(old)
                    self._add(new)
                    return True
        return False

    # ------------------------------------------------------------------- step 5
    def fill(self, balance):
        """Fill the other places. Their photos show people too, so some of those that were
        chosen for coverage can now be replaced by better ones."""
        self._fill(balance)
        while self._replace_one(balance) or self._improve_one():
            pass

    def _replace_one(self, balance):
        for old, needed in self._needs():
            if not needed:
                self._remove(old)
                self._fill(balance)          # this can choose the same one again
                return True
        return False

    def _fill(self, balance):
        """Fill the places by score, a little in favour of those who appear less often
        than average."""
        photos, bits = self._photos, range(len(self._people.everyone))
        people = {i: [b for b in bits if self._shown[i] >> b & 1]
                  for i, p in enumerate(photos) if p.standard and not p.left_out}
        waiting = sorted(people, key=lambda i: (-photos[i].score, i))
        times = [0] * len(bits)
        for those in self._in_group.values():
            for b in {b for i in those for b in bits if self._shown[i] >> b & 1}:
                times[b] += 1

        def balanced(i):
            if not people[i] or not any(times):
                return photos[i].score
            average = sum(times) / sum(map(bool, times))
            own = sum(times[b] for b in people[i]) / len(people[i])
            return photos[i].score + balance * (average - own) / max(average, own)

        while not self._is_full():
            best, highest = None, None
            waiting = [i for i in waiting if not self._of_group(i)]
            for i in waiting:
                if best is not None and photos[i].score + balance < highest:
                    break                    # no later one can be better
                score = balanced(i)
                if best is None or score > highest:
                    best, highest = i, score
            if best is None:
                return
            self._add(best, for_coverage=False)
            for b in people[best]:
                times[b] += 1
