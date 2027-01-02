"""Cull, Dedup and Rank for one photo folder, finding people, which the selection only uses
with People Coverage, and looking for crops and brighter versions of the selected photos.

The page runs one step at a time, with Analysis, and shows it live. The command line runs
them all with run(). Both get the same result, because they use the same methods of Analysis
and the same modules that decide: decide.py, coverage.py, people.py, crops.py and brighter.py,
and dedup.py for the groups. It doesn't depend on how many photos are measured at the same
time either.
"""

from dataclasses import dataclass, field, replace
from typing import Optional, Tuple

from . import bodies, brighter, crops, dates, decide, faces, images, improvements, workers
from .coverage import Coverage, choose
from .dedup import FastBatchDeduplicator, capture_time
from .folders import list_images
from .measure import GONE, PhotoProblem, features_of, measure, signature_of
from .people import everyone, without_ignored
from .ranking import PhotoScoreV3
from .store import INCLUDED, REMOVED

DEFAULT_WEIGHTS = {'aesthetic': 30, 'composition': 22, 'technical': 20,
                   'sharpness': 16, 'color': 12}


@dataclass(frozen=True)
class Settings:
    """What the user can choose, with the defaults. The limits are in SETTINGS."""
    strictness: float = 1.0
    adaptive: bool = True
    rescue: bool = True
    similarity: float = 0.8
    type: str = 'all'            # or raw, jpg, heic, ext:nef, …
    pairs: str = 'both'          # or raw, jpg
    weights: dict = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    top: int = 50
    profile: str = 'whatsapp-hd'
    original_names: bool = False     # an export keeps the photos' names, without the rank
    people_coverage: int = 0         # in how many photos everyone should appear; 0 is off
    alike: float = faces.CURRENT.alike      # two faces, to be the same person
    suggest_crops: bool = False
    suggest_brighter: bool = False
    # Only the photos that were taken from `start` to `end`, as in dates.py, or None.
    start: Optional[str] = None
    end: Optional[str] = None


@dataclass(frozen=True)
class Setting:
    """What a field of Settings can be. `kind` is 'number', 'whole' (a whole number), 'switch',
    'choice', 'file type' or 'weights' (a whole number for each)."""
    name: str                                       # of the field
    label: str                                      # for messages
    kind: str
    limits: Optional[Tuple[float, float]] = None    # both are allowed. See limits_of()
    choices: Tuple[str, ...] = ()
    asked_as: Optional[str] = None                  # its name in a request, if that is another one

    @property
    def in_request(self):
        """Its name in the requests and answers of the page's server."""
        return self.asked_as or self.name


# Every setting that the page and the command line can set, by the name of its field. Both take the
# limits from here. Not `profile` and `original_names`, which the export checks, and not the dates,
# which each step has.
SETTINGS = {setting.name: setting for setting in (
    Setting('strictness', 'Strictness', 'number', (0.6, 1.6)),
    Setting('adaptive', 'Adaptive thresholds', 'switch'),
    Setting('rescue', 'Quality rescue', 'switch'),
    Setting('similarity', 'Similarity', 'number', (0.5, 0.95)),
    Setting('type', 'The file type', 'file type'),
    Setting('pairs', 'RAW+JPG pairs', 'choice', choices=('both', 'raw', 'jpg')),
    Setting('weights', 'The weights', 'weights', (0, 50)),
    Setting('top', 'TOP N', 'whole', (1, 500), asked_as='topn'),
    Setting('people_coverage', 'People Coverage', 'whole', (0, 10)),
    Setting('alike', 'How alike', 'number'),        # its limits belong to the model
    Setting('suggest_crops', 'Suggest crops', 'switch'),
    Setting('suggest_brighter', 'Suggest brighter faces', 'switch'))}


# For every field of Settings, the steps whose results no later step can build on once the field has
# another value than they were made with. Only for the page: run() has no earlier results.
MAKES_OUTDATED = {
    'strictness': (),            # These three make the tiers, and a later step takes those.
    'adaptive': (),
    'rescue': (),
    'similarity': (),            # Rank takes the groups as Dedup made them.
    # Dedup groups only the photos of this type, and only one half of each pair. What it kept lacks
    # those that another value asks for.
    'type': ('dedup',),
    'pairs': ('dedup',),
    'weights': (),               # These eight are only used once the photos have scores.
    'top': (),
    'profile': (),
    'original_names': (),
    'people_coverage': (),
    'alike': (),
    'suggest_crops': (),
    'suggest_brighter': (),
    'start': (),                 # A later step takes the dates of the result that it builds on.
    'end': ()}


def outdated_by(step, made_with, asked):
    """The names of the settings because of which a later step that runs with `asked` can't build on
    the results of `step`, which were `made_with` others. Both are a Settings."""
    return tuple(name for name, steps in MAKES_OUTDATED.items()
                 if step in steps and getattr(made_with, name) != getattr(asked, name))


def defaults():
    """The settings before the user chooses any. How alike faces must be depends on the model
    that is in use now."""
    return Settings(alike=faces.CURRENT.alike)


def limits_of(name):
    """(the lowest, the highest value) of a number, or of each weight."""
    return faces.CURRENT.alike_range if name == 'alike' else SETTINGS[name].limits


def described():
    """{its name in a request: its default, and its limits or choices} of each setting, as plain
    values for the page."""
    held, result = defaults(), {}
    for name, setting in SETTINGS.items():
        result[setting.in_request] = those = {'default': getattr(held, name)}
        if setting.choices:
            those['choices'] = list(setting.choices)
        elif setting.kind in ('number', 'whole', 'weights'):
            those['min'], those['max'] = limits_of(name)
    return result


# For messages and the help of the command line.
FILE_TYPES = 'all, raw, jpg, heic or a format such as ext:nef'


def file_type(text):
    """A file type in the form that Settings has, such as `raw` or `ext:nef`, or None if there is
    no such one."""
    formats = {e.lstrip('.') for e in images.RAW_EXTS | images.HEIF_EXTS} | {
        'jpg', 'png', 'tif', 'tiff', 'bmp', 'webp'}
    value = text.lower()
    return value if value in ('all', 'raw', 'jpg', 'heic') or (
        value.startswith('ext:') and value[4:] in formats) else None


def changed(held, asked):
    """`held`, which is a Settings, with the values of a request in place of its own: (the new
    Settings, None), or (None, why a value can't be used). `asked` can have any value that JSON can
    have. What it doesn't name stays, also each weight, and a name that is no setting is ignored."""
    new = {}
    for name, setting in SETTINGS.items():
        if setting.in_request in asked:
            new[name], why = _checked(setting, asked[setting.in_request], getattr(held, name))
            if why:
                return None, why
    return replace(held, **new), None


def _checked(setting, value, held):
    """(the value as Settings has it, None), or (None, why it can't be used)."""
    label, kind = setting.label, setting.kind
    if kind == 'switch':
        return (value, None) if isinstance(value, bool) else (
            None, f'{label} must be true or false')
    if kind == 'choice':
        return (value, None) if value in setting.choices else (
            None, f'{label} must be one of: {", ".join(setting.choices)}')
    if kind == 'file type':
        known = file_type(value) if isinstance(value, str) else None
        return (known, None) if known else (
            None, f'{label} must be {FILE_TYPES}')
    low, high = limits_of(setting.name)
    if kind == 'number':
        return (float(value), None) if _is_number(value, low, high) else (
            None, f'{label} must be from {low} to {high}')
    if kind == 'whole':
        return (int(value), None) if _is_whole(value, low, high) else (
            None, f'{label} must be a whole number from {low} to {high}')
    if not isinstance(value, dict) or not set(value) <= set(held):
        return None, f'{label} must be given by name, with: {", ".join(held)}'
    for name, weight in value.items():
        if not _is_whole(weight, low, high):
            return None, f'The weight of {name} must be a whole number from {low} to {high}'
    return {**held, **{name: int(weight) for name, weight in value.items()}}, None


def _is_number(value, low, high):
    # For Python, True is a number too. Nothing compares with "not a number", so it is refused.
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and low <= value <= high)


def _is_whole(value, low, high):
    return _is_number(value, low, high) and value == int(value)


class Analysis:
    """What is known about the photos of a folder, filled in by the steps.

    Each step calls `watch(done, total, photo)` before it uses what was measured for
    a photo. That shows the progress, and raises Stopped to end the step.

    With the `photos` of an earlier Analysis, {name: Photo}, it works on those as they were
    then, and not on what is in the folder by now."""

    def __init__(self, store, folder, settings, at_once=None, photos=None):
        self.store, self.folder, self.settings = store, folder, settings
        self.at_once = at_once or workers.photos_at_once()
        self.photos = dict(photos) if photos is not None else {
            p.name: p for p in store.photos(folder, list_images(folder))}
        self.outside = {}            # filled by narrow()
        self.problems = {}           # {name: why it could not be measured}
        self.culled = {}             # {name: what `cull` measured}
        self.marked = set()          # names of culled photos with a tier set by hand
        self.groups = None           # filled by dedup()

    def _for_each(self, names, work, use, watch):
        """workers.for_each(), with a `watch` that gets the photo."""
        workers.for_each(names, work, use, lambda done, total, name: watch(
            done, total, self.photos[name]), self.at_once)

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
        """Call `use(name, values or None)` for each photo, in their order. For `how`, see
        measure()."""
        self._for_each(names, lambda name: self._try(name, step, *how),
                       lambda name, tried: use(name, self._values(name, tried)), watch)

    def not_measured(self, names, *steps):
        """Those of `names` that have no saved values from any of these steps, each given by its
        name and version. Only measuring those takes time."""
        return {name for name in names if all(
            self.store.measurement(self.photos[name], *step) is None for step in steps)}

    # ------------------------------------------------------------------- dates
    def narrow(self, watch):
        """Go on with only the photos in the range of the settings. The others go to
        `outside`, {name: when it was taken, or None}. Comes before all other steps, but
        after listing the whole folder: the store would take what is missing for deleted.
        Photos that are out of reach go to `problems`, because their date is not known.
        Without a range, it reads nothing."""
        start, end = self.settings.start, self.settings.end
        if start is None and end is None:
            return
        errors = {}
        taken = dates.read(self.photos.values(), watch, self.at_once, errors)
        for name, e in errors.items():
            self.problems[name] = GONE if isinstance(e, FileNotFoundError) else e.strerror or str(e)
        self.outside = {name: when for name, when in taken.items()
                        if name not in errors and not dates.is_in(when, start, end)}
        self.photos = {name: photo for name, photo in self.photos.items()
                       if name not in errors and name not in self.outside}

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

    def best(self, included=()):
        """The photos that stand for the groups, in the order of the groups: for each one its
        sharpest photo, or instead those of it that the user `included`."""
        return self.groups.kept(included)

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
        self._faces(entry, model, found, watch)

    def where_faces_are(self, entry, model, found, watch):
        """The same with a model that doesn't describe the faces. For photos in which
        faces.CURRENT has found them already, it uses those."""
        self._faces(entry, model, found, watch, (faces.CURRENT.step, faces.CURRENT.version))

    def _faces(self, entry, model, found, watch, *or_saved):
        def use(name, values):
            if values is not None:         # it can be empty: a photo without faces
                found[name] = faces.from_saved(values)
        self._measure_each(self.photos, entry.step, use, watch, entry.version,
                           faces.measuring(model), *or_saved)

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
    @staticmethod
    def can_be_cropped(those):
        """Whether these faces, all of one photo, are of distant people."""
        return bool(crops.main_people(those, faces.FINDER.smallest))

    def crops(self, entry, model, found, suggested, watch):
        """Look for bodies in the photos whose faces in `found` are of distant people, and
        add their suggestions to the dictionary `suggested`: {name: its Crops}."""
        smallest = faces.FINDER.smallest

        def use(name, values):
            if values is not None:
                those = crops.suggestions(found[name], values['boxes'], values['size'], smallest)
                if those:
                    suggested[name] = those
        self._measure_each([name for name, those in found.items() if self.can_be_cropped(those)],
                           entry.step, use, watch, entry.version, bodies.measuring(model))

    # ---------------------------------------------------------------- brighter
    @staticmethod
    def can_be_brighter(those):
        """Whether some of these faces, all of one photo, are large enough to compare."""
        return bool(crops.main_faces(those, faces.FINDER.smallest))

    def brighter(self, found, suggested, watch):
        """Measure how light the faces in `found` are, in the photos in which some are large
        enough to compare, and add the suggestions for brighter versions to the dictionary
        `suggested`: {name: its Brighter}."""
        entry = faces.FINDER

        def work(name):
            return self._try(name, entry.lightness_step, entry.lightness_version,
                             faces.measuring_lightness(found[name]))

        def use(name, tried):
            values = self._values(name, tried)
            if values is not None:
                how = brighter.suggestion(found[name], values, entry.smallest)
                if how:
                    suggested[name] = how
        self._for_each([name for name, those in found.items() if self.can_be_brighter(those)],
                       work, use, watch)

    # --------------------------------------------------------------- selection
    def left_out(self, can_be_selected, ranked=(), included=()):
        """The photos that the user left out, as decide.left_out() says."""
        return decide.left_out(self.photos, can_be_selected, self.store.marks(self.folder),
                               self.settings, ranked, included)

    def ignored_faces(self, entry):
        """{name: the numbers of the faces that the user ignores}, as it is now."""
        return self.store.ignored_faces(self.folder, entry.step, entry.version)

    def _score(self, name, values):
        return PhotoScoreV3(name, str(self.photos[name].path), **values)


def with_everyone(scores, others, weights, top, each, groups, left_out, found, sharpness,
                  alike, ignored, included=(), removed=()):
    """The selection with People Coverage, for the page and the command line: its Coverage,
    the people that this is about, and separately those whom the user ignores. For the
    arguments, see choose(); `found` is {name: its faces}, and `ignored` {name: the numbers
    of those that are ignored}. The `removed` photos are never chosen: they count as left out,
    and as photos that can't be in the standard selection."""
    people, _, _ = everyone(found, alike, faces.CURRENT.smallest)
    people, not_counted = without_ignored(people, ignored)
    result = choose([s for s in scores if s.filename not in removed],
                    others + [s for s in scores if s.filename in removed], weights, top, each,
                    groups, set(left_out).union(removed), people, sharpness, faces.SHARP_ENOUGH,
                    included)
    return replace(result, ignored=len(not_counted)), people, not_counted


def by_choice(decisions):
    """(the names of the photos that the user included, and of those that the user removed), from
    {name: choice} as the store has it."""
    return ({name for name, choice in decisions.items() if choice == INCLUDED},
            {name for name, choice in decisions.items() if choice == REMOVED})


@dataclass
class Result:
    """The outcome of run()."""
    decisions: list              # a decide.Decision for each photo, by name
    tiers: dict                  # {name: tier}
    marked: set                  # names of the photos whose tier was set by hand
    groups: dict                 # {name: the photo that represents its group}
    scores: dict                 # {name: PhotoScoreV3}
    # {name: INCLUDED or REMOVED} of the photos in the folder that the user decided about.
    decided: dict = field(default_factory=dict)
    coverage: Optional[Coverage] = None      # with People Coverage
    # Names of photos that could be read, but not searched for faces.
    no_faces: list = field(default_factory=list)
    # {name of a kind of improvement: its improvements.Found}, for those that were asked for.
    # Without suggestions for the photos that the user keeps as they are.
    searches: dict = field(default_factory=dict)
    # What the user accepted, as to_apply() returns it.
    crops: dict = field(default_factory=dict)
    brighter: dict = field(default_factory=dict)

    def selected(self):
        """Best first."""
        return sorted((d for d in self.decisions if d.rank), key=lambda d: d.rank)

    def suggested(self, kind):
        """{name: what is suggested} for a kind of improvement, by its name."""
        return self.searches[kind].suggested if kind in self.searches else {}

    def not_searched(self, kind):
        """The names of the photos with known faces that could not be searched for this kind."""
        found = self.searches.get(kind)
        return [name for name in found.problems if name not in found.no_faces] if found else []


@dataclass(frozen=True)
class Accepted:
    """A crop or a brighter version that the user accepted."""
    photo: object              # the Photo that the user saw
    what: object               # a box, or a Brighter

    def now(self):
        """The box or the Brighter, or None if the photo was changed since."""
        try:
            return self.what if self.photo.is_unchanged() else None
        except OSError:
            return None


def to_apply(photos, accepted):
    """{path: its Accepted} for an export of these `photos` ({name: Photo}), from the crops
    or the brighter versions that the user accepted, {name: its box or its Brighter}."""
    return {str(photos[name].path): Accepted(photos[name], what)
            for name, what in accepted.items() if name in photos}


def run(store, folder, settings, watch, model=None, loaded=()):
    """Cull, Dedup and Rank, and then what the settings ask for: People Coverage, and looking
    for improvements of the selected photos. The page doesn't use this: there, also God Mode
    starts one step after the other. `watch(step, done, total, photo)` is called as in Analysis.
    People Coverage needs the loaded `model` of faces.CURRENT, and improvements need those of
    improvements.entries_of() their kinds, `loaded`."""
    def step(name):
        return lambda *progress: watch(name, *progress)

    analysis = Analysis(store, folder, settings)
    in_folder = list(analysis.photos)
    choices = {name: choice for name, choice in store.decisions(folder).items()
               if name in analysis.photos}
    included, removed = by_choice(choices)
    analysis.narrow(step('dates'))
    analysis.cull(step('cull'))
    tiers = {name: tier for name, (tier, _) in analysis.tiers().items()}

    sharp_enough = decide.kept(tiers, included)
    names, reasons, _ = decide.without_other_types(sharp_enough, settings)
    reasons.update({name: 'blurry' for name in set(tiers).difference(sharp_enough)})
    analysis.dedup(names, step('dedup'))
    best, scores, others = analysis.best(included), [], []
    analysis.rank(best, scores, step('rank'))

    left_out = [name for name in tiers if name not in set(best)]
    analysis.rank_others(left_out, others, step('others'))
    groups = analysis.groups.keys(included)
    covered, problems = None, dict(analysis.problems)
    if settings.people_coverage:
        found, sharpness = {}, {}
        analysis.people(faces.CURRENT, model, found, step('faces'))
        analysis.face_sharpness(faces.CURRENT, found, sharpness, step('sharpness'))
        covered, *_ = with_everyone(scores, others, settings.weights, settings.top,
                                    settings.people_coverage, groups,
                                    analysis.left_out(sharp_enough, included=included), found,
                                    sharpness, settings.alike,
                                    analysis.ignored_faces(faces.CURRENT), included, removed)
    no_faces = [name for name in analysis.problems if name not in problems]
    selection = decide.select(in_folder, reasons, problems, groups, scores, settings, covered,
                              analysis.outside, included, removed)

    # Improvements are only looked for in the selected photos, best first.
    chosen = sorted((d for d in selection if d.rank), key=lambda d: d.rank)
    selected = Analysis(store, folder, settings,
                        photos={d.name: analysis.photos[d.name] for d in chosen})
    searches = {}
    for kind, found in improvements.search(
            selected, improvements.asked_for(settings), loaded,
            lambda kind, found: step(kind.progress if kind else 'faces')):
        for name in kind.kept(selected):
            found.suggested.pop(name, None)
        no_faces += [name for name in found.no_faces if name not in no_faces]
        searches[kind.name] = found
    return Result(
        decisions=selection,
        tiers=tiers, marked=analysis.marked, groups=groups,
        scores={s.filename: s for s in scores + others}, decided=choices,
        coverage=covered,
        no_faces=no_faces, searches=searches,
        crops=to_apply(analysis.photos, store.crops(folder)),
        brighter=to_apply(analysis.photos, store.brighter(folder)))
