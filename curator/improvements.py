"""The kinds of improvement that Photo Curator can suggest for the selected photos: closer crops,
and brighter versions of photos with dark faces.

Each kind is described once, in KINDS. How its photos are measured is in Analysis in pipeline.py,
and the rules that decide are in crops.py and brighter.py. What is suggested only applies after
the user accepted it.
"""

from dataclasses import dataclass
from typing import Callable

from . import bodies, faces


@dataclass(frozen=True)
class Kind:
    """A kind of improvement. `those` are the faces of one photo, and `found` is {name: its
    faces}. The model entries are looked up when they are used, because tests replace them."""
    name: str                # in the addresses of the page's server, and in the results of `run`
    what: str                # in the texts of the page
    feature: str             # in the messages of the command line
    setting: str             # the field of Settings that switches it on
    progress: str            # what `watch` of pipeline.run() gets while it is looked for
    entries: Callable        # (): the entries of the models that it needs, first faces.FINDER
    measurement: Callable    # (): the name and version of what is measured for it
    needs: Callable          # (analysis, those): whether the photo has to be measured for it
    # (analysis, loaded, found, suggested, watch): adds to `suggested`, as search() says.
    # `loaded` is {entry: its loaded model}.
    look_for: Callable
    # (analysis): the names of the photos that the user wants to keep without it.
    kept: Callable = lambda analysis: ()


BRIGHTER = Kind(
    name='brighter', what='brighter versions', feature='Suggestions for brighter faces',
    setting='suggest_brighter', progress='lightness',
    entries=lambda: (faces.FINDER,),
    measurement=lambda: (faces.FINDER.lightness_step, faces.FINDER.lightness_version),
    needs=lambda analysis, those: analysis.can_be_brighter(those),
    look_for=lambda analysis, loaded, *how: analysis.brighter(*how),
    kept=lambda analysis: analysis.store.kept_as_they_are(analysis.folder))

CROPS = Kind(
    name='crops', what='crops', feature='Crop suggestions', setting='suggest_crops',
    progress='bodies',
    entries=lambda: (faces.FINDER, bodies.CURRENT),
    measurement=lambda: (bodies.CURRENT.step, bodies.CURRENT.version),
    needs=lambda analysis, those: analysis.can_be_cropped(those),
    look_for=lambda analysis, loaded, *how: analysis.crops(
        bodies.CURRENT, loaded[bodies.CURRENT], *how))

KINDS = (BRIGHTER, CROPS)    # in the order in which they are looked for


def asked_for(settings):
    """The kinds that these settings switch on."""
    return [kind for kind in KINDS if getattr(settings, kind.setting)]


def entries_of(kinds):
    """The entries of all models that these kinds need, each of them once."""
    return list(dict.fromkeys(entry for kind in kinds for entry in kind.entries()))


@dataclass(frozen=True)
class Found:
    """What a search for one kind found."""
    suggested: dict          # {name: its Crops or its Brighter}
    # {name: why} of the photos that could not be searched for it. Those in which not even the
    # faces could be looked for are also in `no_faces`, which is the same for each kind.
    problems: dict
    no_faces: dict


def search(analysis, kinds, loaded, watching, into=None):
    """Look for these kinds of improvement in the photos of an Analysis. Yields (kind, its Found)
    when the search for a kind is complete, before the next one begins. The caller decides what
    happens with a photo that could not be searched, or that the user keeps as it is.

    `loaded` are the loaded models of entries_of(kinds), in that order. `watching(kind, found)` is
    called before each part, and returns its `watch`, as in Analysis. The first part, with None for
    the kind, looks for the faces, {name: its faces}, and adds them to `found` while it runs.
    The suggestions are added to `into[kind.name]` as soon as they are found, if it is given."""
    if not kinds:
        return
    loaded, found = dict(zip(entries_of(kinds), loaded)), {}
    analysis.where_faces_are(faces.FINDER, loaded[faces.FINDER], found, watching(None, found))
    no_faces = analysis.problems
    for kind in kinds:
        # The same photo can fail for each kind, so each one starts with only these problems.
        # Whatever happens with one kind, the other goes on.
        analysis.problems = dict(no_faces)
        suggested = into[kind.name] if into else {}
        kind.look_for(analysis, loaded, found, suggested, watching(kind, found))
        yield kind, Found(suggested, analysis.problems, no_faces)
