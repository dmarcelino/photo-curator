"""The three steps, Cull, Dedup and Rank, for one photo folder, and finding people,
which the selection only uses with People Coverage.

The page runs one step at a time and shows it live; the command line runs the
three steps. Both get the same result, because everything is decided here and in
decide.py.
"""

from dataclasses import dataclass, field
from typing import Optional

from . import decide, faces
from .coverage import Coverage, choose
from .dedup import FastBatchDeduplicator, capture_time
from .folders import list_images
from .measure import PhotoProblem, features_of, measure, signature_of
from .people import everyone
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


class Stopped(Exception):
    """The user asked to stop. Everything that was measured is saved."""


class Analysis:
    """What is known about the photos of a folder, filled in by the steps.

    Each step calls `watch(done, total, photo)` before every photo, which shows
    the progress and raises Stopped to end the step."""

    def __init__(self, store, folder, settings):
        self.store, self.folder, self.settings = store, folder, settings
        self.photos = {p.name: p for p in store.photos(folder, list_images(folder))}
        self.problems = {}           # {name: why it could not be measured}
        self.culled = {}             # {name: what `cull` measured}
        self.marked = set()          # names of culled photos with a tier set by hand
        self.groups = None           # filled by dedup()

    def _measured(self, names, step, watch, *how):
        """Yield (name, values or None) for each photo."""
        for done, name in enumerate(names):
            watch(done, len(names), self.photos[name])
            yield name, self._measure(name, step, *how)

    def _measure(self, name, step, *how):
        try:
            return measure(self.store, self.photos[name], step, *how)
        except PhotoProblem as problem:
            self.problems.setdefault(name, str(problem))
            return None

    # -------------------------------------------------------------------- cull
    def cull(self, watch):
        for name, values in self._measured(self.photos, 'cull', watch):
            if values:
                self.culled[name] = values

    def tiers(self):
        """{name: (tier, rescued)}, with the marks as they are now."""
        marks = self.store.marks(self.folder)
        self.marked = set(marks) & set(self.culled)
        return decide.tiers(self.culled, self.settings, marks)

    # ------------------------------------------------------------------- dedup
    def dedup(self, names, watch):
        """Group the photos that can be selected."""
        self.groups = FastBatchDeduplicator(self.settings.similarity, self._features)
        for name, values in self._measured(names, 'dedup', watch):
            self._group(name, values)

    def use_groups(self, groups):
        """Go on with the groups of an earlier Dedup of this folder."""
        self.groups = groups
        groups.features = self._features

    def _features(self, name):
        values = self._measure(name, 'orb') if name in self.photos else None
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
        for name, values in self._measured(names, 'rank', watch):
            if values:
                scores.append(self._score(name, values))

    def rank_others(self, names, scores, watch):
        """Score the photos that are left out, and find the group of each if
        there was a Dedup. Changes nothing for those that can be selected."""
        for done, name in enumerate(names):
            watch(done, len(names), self.photos[name])
            if self.groups and name not in self.groups.group_of:
                self._group(name, self._measure(name, 'dedup'), left_out=True)
            values = self._measure(name, 'rank')
            if values:
                scores.append(self._score(name, values))

    # ------------------------------------------------------------------ people
    def people(self, entry, model, found, watch):
        """Find the faces in all photos of the folder, whatever the other steps
        say about them, into the dictionary `found`: {name: its faces}."""
        for name, values in self._measured(self.photos, entry.step, watch, entry.version,
                                           faces.measuring(model)):
            if values is not None:         # it can be empty: a photo without faces
                found[name] = faces.from_saved(values)

    def face_sharpness(self, entry, found, sharpness, watch):
        """Measure how sharp the faces in `found` are, into the dictionary
        `sharpness`: {name: a number for each of its faces}."""
        for done, (name, those) in enumerate(found.items()):
            watch(done, len(found), self.photos[name])
            values = self._measure(name, entry.sharpness_step, entry.sharpness_version,
                                   faces.measuring_sharpness(those))
            if values is not None:
                sharpness[name] = values

    def left_out(self, can_be_selected, ranked=()):
        """The photos that the user left out, as decide.left_out() says."""
        return decide.left_out(self.photos, can_be_selected, self.store.marks(self.folder),
                               self.settings, ranked)

    def _score(self, name, values):
        return PhotoScoreV3(name, str(self.photos[name].path), **values)


def with_everyone(scores, others, weights, top, groups, left_out, found, sharpness, alike):
    """The selection with People Coverage, for the page and the command line: its Coverage,
    and the people that this is about. For the arguments, see choose(); `found` is
    {name: its faces}."""
    people, _, _ = everyone(found, alike, faces.CURRENT.smallest)
    return choose(scores, others, weights, top, groups, left_out, people, sharpness,
                  faces.SHARP_ENOUGH), people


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

    def selected(self):
        """Best first."""
        return sorted((d for d in self.decisions if d.rank), key=lambda d: d.rank)


def run(store, folder, settings, watch, model=None):
    """All three steps, as God Mode runs them. `watch(step, done, total, photo)`
    is called before every photo. People Coverage needs the loaded model of
    faces.CURRENT."""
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
    covered, problems = None, dict(analysis.problems)
    if settings.people_coverage:
        found, sharpness = {}, {}
        analysis.people(faces.CURRENT, model, found, step('faces'))
        analysis.face_sharpness(faces.CURRENT, found, sharpness, step('sharpness'))
        covered, _ = with_everyone(scores, others, settings.weights, settings.top, groups,
                                   analysis.left_out(sharp_enough), found, sharpness,
                                   settings.alike)
    return Result(
        decisions=decide.select(analysis.photos, reasons, problems, groups,
                                scores, settings, covered),
        tiers=tiers, marked=analysis.marked, groups=groups,
        scores={s.filename: s for s in scores + others}, coverage=covered,
        no_faces=[name for name in analysis.problems if name not in problems])
