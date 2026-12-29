"""The three steps, Cull, Dedup and Rank, for one photo folder, and finding people,
which the selection only uses with People Coverage.

The page runs one step at a time and shows it live; the command line runs the
three steps. Both get the same result, because everything is decided here and in
decide.py. It doesn't depend on how many photos are measured at the same time either.
"""

import os
import threading
from collections import deque
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, field, replace
from itertools import islice
from typing import Optional

from . import bodies, crops, decide, faces
from .coverage import Coverage, choose
from .dedup import FastBatchDeduplicator, capture_time
from .folders import list_images
from .measure import PhotoProblem, features_of, measure, signature_of
from .people import everyone, without_ignored
from .ranking import PhotoScoreV3

DEFAULT_WEIGHTS = {'aesthetic': 30, 'composition': 22, 'technical': 20,
                   'sharpness': 16, 'color': 12}


@dataclass(frozen=True)
class Settings:
    """What the user can choose, with the defaults that the page shows."""
    strictness: float = 1.0
    adaptive: bool = True
    rescue: bool = True
    similarity: float = 0.8
    type: str = 'all'            # or raw, jpg, heic, ext:nef, …
    pairs: str = 'both'          # or raw, jpg
    weights: dict = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    top: int = 50
    profile: str = 'whatsapp-hd'
    people_coverage: bool = False
    alike: float = faces.CURRENT.alike      # two faces, to be the same person
    suggest_crops: bool = False


class Stopped(Exception):
    """The user asked to stop. Everything that was measured is saved."""


def photos_at_once():
    """How many photos are measured at the same time. Half of the processor cores, so
    that the computer stays usable, and few enough for its memory."""
    return max(1, min(8, (os.cpu_count() or 1) // 2))


class Analysis:
    """What is known about the photos of a folder, filled in by the steps.

    Each step calls `watch(done, total, photo)` before it uses what was measured for
    a photo. That shows the progress, and raises Stopped to end the step."""

    def __init__(self, store, folder, settings, at_once=None):
        self.store, self.folder, self.settings = store, folder, settings
        self.at_once = at_once or photos_at_once()
        self.photos = {p.name: p for p in store.photos(folder, list_images(folder))}
        self.problems = {}           # {name: why it could not be measured}
        self.culled = {}             # {name: what `cull` measured}
        self.marked = set()          # names of culled photos with a tier set by hand
        self.groups = None           # filled by dedup()

    def _for_each(self, names, work, use, watch):
        """Call `work(name)` for several photos at a time, each in a worker thread, and
        `use(name, its result)` in this thread and in the order of `names`, whichever is
        ready first. So `work` must not change anything here.

        No worker is left when this ends, also if it is stopped or fails: photos in
        progress are finished, and the others that were taken on are dropped."""
        names, failed = list(names), threading.Event()

        def unless_failed(name):
            # The photos are started in their order, so use() never gets to one that is
            # skipped here: the result of the one that failed comes first.
            if failed.is_set():
                return None
            try:
                return work(name)
            except BaseException:
                failed.set()
                raise

        # A few more than there are workers, so that a slow photo keeps none waiting. Not
        # all, because Python only ends after everything that was handed to the workers.
        most = 2 * self.at_once if self.at_once > 1 else 1
        coming, taken_on = iter(names), deque()
        pool = ThreadPoolExecutor(self.at_once)
        try:
            for done, name in enumerate(names):
                watch(done, len(names), self.photos[name])
                for other in islice(coming, most - len(taken_on)):
                    taken_on.append(self._start(pool, unless_failed, other))
                use(name, self._result(taken_on.popleft()))
        finally:
            pool.shutdown(cancel_futures=True)

    @staticmethod
    def _result(photo):
        # On Windows, Python can't react to Ctrl-C while it waits for another thread. So
        # wait a moment at a time, or a second Ctrl-C has no effect before the photo is done.
        while not photo.done():
            wait([photo], timeout=0.1)
        return photo.result()

    @staticmethod
    def _start(pool, work, name):
        try:
            return pool.submit(work, name)
        except RuntimeError as error:
            # Only _for_each() shuts down its pool, and not before this. So if no more is
            # accepted, Python itself is ending, because the app is being closed.
            if 'cannot schedule new futures' not in str(error):
                raise
            raise Stopped from None

    def _try(self, name, step, *how):
        """(values, None), or (None, why it could not be measured)."""
        try:
            return measure(self.store, self.photos[name], step, *how), None
        except PhotoProblem as problem:
            return None, str(problem)

    def _values(self, name, tried):
        """The values in what _try() returned, or None. Remembers the problem."""
        values, problem = tried
        if problem is not None:
            self.problems.setdefault(name, problem)
        return values

    def _measure_each(self, names, step, use, watch, *how):
        """Call `use(name, values or None)` for each photo, in their order."""
        self._for_each(names, lambda name: self._try(name, step, *how),
                       lambda name, tried: use(name, self._values(name, tried)), watch)

    # -------------------------------------------------------------------- cull
    def cull(self, watch):
        def use(name, values):
            if values:
                self.culled[name] = values
        self._measure_each(self.photos, 'cull', use, watch)

    def tiers(self):
        """{name: (tier, rescued)}, with the marks as they are now."""
        marks = self.store.marks(self.folder)
        self.marked = set(marks) & set(self.culled)
        return decide.tiers(self.culled, self.settings, marks)

    # ------------------------------------------------------------------- dedup
    def dedup(self, names, watch):
        """Group the photos that can be selected."""
        self.groups = FastBatchDeduplicator(self.settings.similarity, self._features)
        self._measure_each(names, 'dedup', self._group, watch)

    def use_groups(self, groups):
        """Go on with the groups of an earlier Dedup of this folder."""
        self.groups = groups
        groups.features = self._features

    def _features(self, name):
        if name not in self.photos:
            return None
        values = self._values(name, self._try(name, 'orb'))
        return features_of(values) if values else None

    def _group(self, name, values, left_out=False):
        if values:
            self.groups.add_photo(name, values['sharpness'], signature_of(values),
                                  capture_time(values['date']), left_out)
        else:                        # never a duplicate
            self.groups.add_photo(name, 0.0, None, None, left_out)

    def best(self):
        """The photo that represents each group, in the order of the groups."""
        return [c.best for c in self.groups.clusters if not c.left_out]

    # -------------------------------------------------------------------- rank
    def rank(self, names, scores, watch):
        """Score the photos that can be selected, into the list `scores`."""
        def use(name, values):
            if values:
                scores.append(self._score(name, values))
        self._measure_each(names, 'rank', use, watch)

    def rank_others(self, names, scores, watch):
        """Score the photos that are left out, and find the group of each if
        there was a Dedup. Changes nothing for those that can be selected."""
        def work(name):
            # Only use(), for this photo, gives it a group.
            grouped = not self.groups or name in self.groups.group_of
            return None if grouped else self._try(name, 'dedup'), self._try(name, 'rank')

        def use(name, tried):
            for_group, for_score = tried
            if for_group:
                self._group(name, self._values(name, for_group), left_out=True)
            values = self._values(name, for_score)
            if values:
                scores.append(self._score(name, values))
        self._for_each(names, work, use, watch)

    # ------------------------------------------------------------------ people
    def people(self, entry, model, found, watch):
        """Find the faces in all photos of the folder, whatever the other steps
        say about them, into the dictionary `found`: {name: its faces}."""
        def use(name, values):
            if values is not None:         # it can be empty: a photo without faces
                found[name] = faces.from_saved(values)
        self._measure_each(self.photos, entry.step, use, watch, entry.version,
                           faces.measuring(model))

    def face_sharpness(self, entry, found, sharpness, watch):
        """Measure how sharp the faces in `found` are, into the dictionary
        `sharpness`: {name: a number for each of its faces}."""
        def work(name):
            return self._try(name, entry.sharpness_step, entry.sharpness_version,
                             faces.measuring_sharpness(found[name]))

        def use(name, tried):
            values = self._values(name, tried)
            if values is not None:
                sharpness[name] = values
        self._for_each(found, work, use, watch)

    # ------------------------------------------------------------------- crops
    def crops(self, entry, model, found, suggested, watch):
        """Look for bodies in the photos whose faces in `found` are of distant people, and
        add their suggestions to the dictionary `suggested`: {name: its Crops}. For the
        page and the command line, whether or not a photo is selected."""
        smallest = faces.CURRENT.smallest

        def use(name, values):
            if values is not None:
                those = crops.suggestions(found[name], values['boxes'], values['size'], smallest)
                if those:
                    suggested[name] = those
        self._measure_each([name for name, those in found.items()
                            if crops.main_people(those, smallest)],
                           entry.step, use, watch, entry.version, bodies.measuring(model))

    # --------------------------------------------------------------- selection
    def left_out(self, can_be_selected, ranked=()):
        """The photos that the user left out, as decide.left_out() says."""
        return decide.left_out(self.photos, can_be_selected, self.store.marks(self.folder),
                               self.settings, ranked)

    def ignored_faces(self, entry):
        """{name: the numbers of the faces that the user ignores}, as it is now."""
        return self.store.ignored_faces(self.folder, entry.step, entry.version)

    def _score(self, name, values):
        return PhotoScoreV3(name, str(self.photos[name].path), **values)


def with_everyone(scores, others, weights, top, groups, left_out, found, sharpness, alike,
                  ignored):
    """The selection with People Coverage, for the page and the command line: its Coverage,
    the people that this is about, and separately those whom the user ignores. For the
    arguments, see choose(); `found` is {name: its faces}, and `ignored` {name: the numbers
    of those that are ignored}."""
    people, _, _ = everyone(found, alike, faces.CURRENT.smallest)
    people, not_counted = without_ignored(people, ignored)
    result = choose(scores, others, weights, top, groups, left_out, people, sharpness,
                    faces.SHARP_ENOUGH)
    return replace(result, ignored=len(not_counted)), people, not_counted


@dataclass
class Result:
    """The outcome of all three steps."""
    decisions: list              # a decide.Decision for each photo, by name
    tiers: dict                  # {name: tier}
    marked: set                  # names of the photos whose tier was set by hand
    groups: dict                 # {name: the photo that represents its group}
    scores: dict                 # {name: PhotoScoreV3}
    coverage: Optional[Coverage] = None      # with People Coverage
    # Names of photos that could be read, but not searched for faces.
    no_faces: list = field(default_factory=list)
    suggested: dict = field(default_factory=dict)      # {name: its Crops}, if asked for
    # Names of photos that could not be searched for bodies then.
    no_bodies: list = field(default_factory=list)
    crops: dict = field(default_factory=dict)          # as accepted_crops() returns them

    def selected(self):
        """Best first."""
        return sorted((d for d in self.decisions if d.rank), key=lambda d: d.rank)


@dataclass(frozen=True)
class AcceptedCrop:
    photo: object              # the Photo that the user saw
    box: tuple

    def now(self):
        """The box, or None if the photo was changed since."""
        try:
            return self.box if self.photo.is_unchanged() else None
        except OSError:
            return None


def accepted_crops(photos, boxes):
    """{path: its AcceptedCrop} for an export of these `photos` ({name: Photo}), from the
    `boxes` that the user accepted ({name: box})."""
    return {str(photos[name].path): AcceptedCrop(photos[name], box)
            for name, box in boxes.items() if name in photos}


def run(store, folder, settings, watch, model=None, body_model=None):
    """All three steps, as God Mode runs them. `watch(step, done, total, photo)`
    is called as in Analysis. People Coverage and suggestions for crops need the
    loaded model of faces.CURRENT, and suggestions also that of bodies.CURRENT."""
    def step(name):
        return lambda *progress: watch(name, *progress)

    analysis = Analysis(store, folder, settings)
    analysis.cull(step('cull'))
    tiers = {name: tier for name, (tier, _) in analysis.tiers().items()}

    sharp_enough = [name for name, tier in tiers.items() if tier != 'blurry']
    names, reasons, _ = decide.without_other_types(sharp_enough, settings)
    reasons.update({name: 'blurry' for name, tier in tiers.items() if tier == 'blurry'})
    analysis.dedup(names, step('dedup'))
    best, scores, others = analysis.best(), [], []
    analysis.rank(best, scores, step('rank'))

    left_out = [name for name in tiers if name not in set(best)]
    analysis.rank_others(left_out, others, step('others'))
    groups = {name: c.best for name, c in analysis.groups.group_of.items()}
    covered, problems, found, sharpness = None, dict(analysis.problems), {}, {}
    if settings.people_coverage or settings.suggest_crops:
        analysis.people(faces.CURRENT, model, found, step('faces'))
    if settings.people_coverage:
        analysis.face_sharpness(faces.CURRENT, found, sharpness, step('sharpness'))
        covered, *_ = with_everyone(scores, others, settings.weights, settings.top, groups,
                                    analysis.left_out(sharp_enough), found, sharpness,
                                    settings.alike, analysis.ignored_faces(faces.CURRENT))
    no_faces = [name for name in analysis.problems if name not in problems]
    suggested = {}
    if settings.suggest_crops:
        analysis.crops(bodies.CURRENT, body_model, found, suggested, step('bodies'))
    return Result(
        decisions=decide.select(analysis.photos, reasons, problems, groups,
                                scores, settings, covered),
        tiers=tiers, marked=analysis.marked, groups=groups,
        scores={s.filename: s for s in scores + others}, coverage=covered,
        no_faces=no_faces, suggested=suggested,
        no_bodies=[name for name in analysis.problems
                   if name not in problems and name not in no_faces],
        crops=accepted_crops(analysis.photos, store.crops(folder)))
