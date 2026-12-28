"""The three steps, Cull, Dedup and Rank, for one photo folder, and People, which
is separate from them.

The page runs one step at a time and shows it live; the command line runs the
three steps. Both get the same result, because everything is decided here and in
decide.py.
"""

from dataclasses import dataclass, field

from . import decide, faces
from .dedup import FastBatchDeduplicator, capture_time
from .folders import list_images
from .measure import PhotoProblem, features_of, measure, signature_of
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

    def _score(self, name, values):
        return PhotoScoreV3(name, str(self.photos[name].path), **values)


@dataclass
class Result:
    """The outcome of all three steps."""
    decisions: list              # a decide.Decision for each photo, by name
    tiers: dict                  # {name: tier}
    marked: set                  # names of the photos whose tier was set by hand
    groups: dict                 # {name: the photo that represents its group}
    scores: dict                 # {name: PhotoScoreV3}

    def selected(self):
        """Best first."""
        return sorted((d for d in self.decisions if d.rank), key=lambda d: d.rank)


def run(store, folder, settings, watch):
    """All three steps, as God Mode runs them. `watch(step, done, total, photo)`
    is called before every photo."""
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
    return Result(
        decisions=decide.select(analysis.photos, reasons, analysis.problems, groups,
                                scores, settings),
        tiers=tiers, marked=analysis.marked, groups=groups,
        scores={s.filename: s for s in scores + others})

