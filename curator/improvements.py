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
    entries: Callable        # (): the entries of the models that it needs, first faces.FINDER
    measurement: Callable    # (): the name and version of what is measured for it
    needs: Callable          # (analysis, those): whether the photo has to be measured for it
    # (analysis, loaded, found, suggested, watch): adds to `suggested`, {name: what is suggested}.
    # `loaded` is {entry: its loaded model}.
    look_for: Callable


BRIGHTER = Kind(
    name='brighter', what='brighter versions', feature='Suggestions for brighter faces',
    setting='suggest_brighter',
    entries=lambda: (faces.FINDER,),
    measurement=lambda: (faces.FINDER.lightness_step, faces.FINDER.lightness_version),
    needs=lambda analysis, those: analysis.can_be_brighter(those),
    look_for=lambda analysis, loaded, *how: analysis.brighter(*how))

CROPS = Kind(
    name='crops', what='crops', feature='Crop suggestions', setting='suggest_crops',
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
