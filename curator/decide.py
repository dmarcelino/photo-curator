"""What to keep: tiers, which photos can be selected, and the selection.

Calculates from saved values and settings only, and opens no file, so other
settings give a new result at once.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np

from .folders import collapse_raw_jpg_pairs, filter_ftype
from .images import is_raw

CATEGORIES = ['composition', 'technical', 'sharpness', 'color', 'aesthetic']

BASE_BLUR, BASE_SHARP = 90.0, 230.0   # sharpness limits when not adaptive


# --------------------------------------------------------------------------- #
#  Tiers
# --------------------------------------------------------------------------- #
def _limits(values, settings):
    """(blur limit, sharp limit, quality that rescues a photo) for a folder."""
    if settings.adaptive and values:
        median = float(np.median([v['sharpness'] for v in values.values()]))
        # Sharpness is ~log-distributed; keep the blur floor LOW and the
        # Soft band WIDE so slightly-soft (Topaz-recoverable) frames are
        # kept rather than culled. Only clearly-soft frames fall below.
        blur_lo = max(30.0, median * 0.25)
        sharp_hi = max(blur_lo * 1.5, median * 0.70)
    else:
        blur_lo, sharp_hi = BASE_BLUR, BASE_SHARP
    qualities = [v['quality'] for v in values.values()]
    q_rescue = float(np.percentile(qualities, 70)) if qualities else 65.0
    return blur_lo * settings.strictness, sharp_hi * settings.strictness, q_rescue


def classify_sharpness(region_s, q, blur_lo, sharp_hi, q_rescue, rescue_on):
    """Three tiers + quality rescue. Returns (tier, rescued)."""
    if region_s >= sharp_hi:
        return 'sharp', False
    if region_s >= blur_lo:
        return 'soft', bool(rescue_on and q >= q_rescue)   # ★ if well-composed
    # below blur floor — normally Blurry, but rescue a near-miss that's gorgeous
    if rescue_on and q >= q_rescue and region_s >= blur_lo * 0.6:
        return 'soft', True
    return 'blurry', False


def tiers(values, settings, marks):
    """{name: (tier, rescued)} from what `cull` measured. A tier in `marks` was
    set by hand, and wins."""
    limits = _limits(values, settings)
    return {name: (marks[name], False) if name in marks
            else classify_sharpness(v['sharpness'], v['quality'], *limits, settings.rescue)
            for name, v in values.items()}


def kept(tiers, included=()):
    """The names of the photos that Cull hands on, in their order: those that are not blurry, and
    those that the user included. `tiers` is {name: tier}."""
    return [name for name, tier in tiers.items() if tier != 'blurry' or name in included]


# --------------------------------------------------------------------------- #
#  Which photos can be selected
# --------------------------------------------------------------------------- #
def without_other_types(names, settings):
    """(names of the chosen file type and RAW+JPG setting, {other name: reason},
    number of RAW+JPG pairs of which one was left out)"""
    right_type = filter_ftype(names, settings.type)
    kept, pairs = collapse_raw_jpg_pairs(right_type, settings.pairs)
    reasons = {name: 'other type' for name in set(names).difference(right_type)}
    reasons.update({name: 'pair' for name in set(right_type).difference(kept)})
    return kept, reasons, pairs


def left_out(names, can_be_selected, marks, settings, ranked=(), included=()):
    """The names of the photos that the user left out: marked blurry by hand, unless they are
    `included`, or not of the chosen file type or RAW+JPG setting. So not those that only Cull
    calls blurry. Of a pair, the half that was `ranked` or else `can_be_selected` stays,
    whatever the setting, which can be newer than the last Dedup."""
    everything, names = names, [name for name in names
                                if marks.get(name) != 'blurry' or name in included]
    ranked = set(names).intersection(ranked)
    halves = {_other_half(name) for name in ranked}
    first = ranked.union(name for name in can_be_selected if _half(name) not in halves)
    kept, _, _ = without_other_types([n for n in names if n in first], settings)
    others, _, _ = without_other_types([n for n in names if n not in first], settings)
    if settings.pairs != 'both':
        halves = {_other_half(name) for name in kept}
        others = [name for name in others if _half(name) not in halves]
    return set(everything).difference(kept, others)


def _half(name):
    return Path(name).stem.lower(), is_raw(name)


def _other_half(name):
    stem, raw = _half(name)
    return stem, not raw


# --------------------------------------------------------------------------- #
#  Selection
# --------------------------------------------------------------------------- #
def weighted_overall(score, weights):
    total = sum(max(0, v) for v in weights.values()) or 1.0
    return sum(max(0, weights.get(k, 0)) * getattr(score, k, 0.0) for k in CATEGORIES) / total


def ranked(scores, weights):
    """Best first; in their given order if the scores are equal."""
    return sorted(scores, key=lambda s: weighted_overall(s, weights), reverse=True)


def with_places(best_first, top, is_fixed):
    """Those that get one of `top` places, in their order: all for which `is_fixed` says so, and
    the first of the others for the places that are left. So more than `top` if more are fixed."""
    left = top - sum(map(is_fixed, best_first))
    selection = []
    for item in best_first:
        if is_fixed(item):
            selection.append(item)
        elif left > 0:
            selection.append(item)
            left -= 1
    return selection


def chosen(scores, weights, top, included=()):
    """The standard selection, best first: the scores of the `included` photos, and the best
    of the others for the places that are left. With `top` or more included photos, only those."""
    return with_places(ranked(scores, weights), top, lambda s: s.filename in included)


REASONS = ('selected', 'blurry', 'similar', 'other type', 'other date', 'pair', 'below top',
           'made room', 'unreadable', 'removed')

FOR_COVERAGE = 'so that everyone appears'
WITH_BLURRED_FACE = 'so that everyone appears, although the face is blurred'
WITHOUT_DATE = 'no date was found in the photo'
INCLUDED = 'you included it'


@dataclass
class Decision:
    """Whether a photo was selected, and why."""
    name: str
    reason: str                         # one of REASONS
    # For `unreadable`, what is wrong. For `other date`, whether none was found. For
    # `selected`, whether it is for People Coverage. Never who is in the photo.
    detail: str = ''
    rank: Optional[int] = None          # for `selected`
    represented_by: Optional[str] = None      # for `similar`, and `made room` if there is one


def select(names, reasons, problems, best_of, scores, settings, coverage=None, outside=(),
           included=(), removed=()):
    """A Decision for each of `names`.

    reasons   {name: `blurry`, `other type` or `pair`}
    problems  {name: why it could not be measured}
    best_of   {name: the photo that represents its group}
    scores    the scores of the photos that can be selected
    coverage  the selection with People Coverage, instead of the standard one
    outside   {name: when it was taken, or None} of the photos outside the date range
    included  the names of the photos that the user included
    removed   and of those that the user removed, which are never selected"""
    picked = coverage.selected if coverage else [s.filename for s in chosen(
        [s for s in scores if s.filename not in removed], settings.weights, settings.top, included)]
    selected = {name: rank for rank, name in enumerate(picked, 1)}
    # People Coverage can choose another photo of a group, or a second one.
    representing = {}
    for name in picked:
        representing.setdefault(best_of.get(name, name), name)

    def decide(name):
        if name in outside:
            return Decision(name, 'other date', '' if outside[name] else WITHOUT_DATE)
        group = best_of.get(name, name)
        if name in selected:
            return Decision(name, 'selected', _detail(name, coverage, included),
                            rank=selected[name])
        if coverage and name in coverage.made_room:
            return Decision(name, 'made room', represented_by=representing.get(group))
        if name in problems:
            return Decision(name, 'unreadable', problems[name])
        if name in removed:
            return Decision(name, 'removed')
        if name in reasons:
            return Decision(name, reasons[name])
        if representing.get(group, group) != name:
            return Decision(name, 'similar', represented_by=representing.get(group, group))
        return Decision(name, 'below top')
    return [decide(name) for name in names]


def _detail(name, coverage, included):
    if name in included:
        return INCLUDED
    if not coverage or name not in coverage.chosen:
        return ''
    return WITH_BLURRED_FACE if name in coverage.blurred else FOR_COVERAGE
