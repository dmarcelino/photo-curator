"""What to keep: tiers, which photos can be selected, and the selection.

Calculates from saved values and settings only, and opens no file, so other
settings give a new result at once.
"""

from dataclasses import dataclass
from typing import Optional

import numpy as np

from .folders import collapse_raw_jpg_pairs, filter_ftype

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


# --------------------------------------------------------------------------- #
#  Selection
# --------------------------------------------------------------------------- #
def weighted_overall(score, weights):
    total = sum(max(0, v) for v in weights.values()) or 1.0
    return sum(max(0, weights.get(k, 0)) * getattr(score, k, 0.0) for k in CATEGORIES) / total


def ranked(scores, weights):
    """Best first; in their given order if the scores are equal."""
    return sorted(scores, key=lambda s: weighted_overall(s, weights), reverse=True)


REASONS = ('selected', 'blurry', 'similar', 'other type', 'pair', 'below top', 'unreadable')


@dataclass
class Decision:
    """Whether a photo was selected, and why."""
    name: str
    reason: str                         # one of REASONS
    detail: str = ''                    # for `unreadable`: what is wrong
    rank: Optional[int] = None          # for `selected`
    represented_by: Optional[str] = None      # for `similar`


def select(names, reasons, problems, best_of, scores, settings):
    """A Decision for each of `names`.

    reasons   {name: `blurry`, `other type` or `pair`}
    problems  {name: why it could not be measured}
    best_of   {name: the photo that represents its group}
    scores    the scores of the photos that can be selected"""
    selected = {s.filename: rank for rank, s in
                enumerate(ranked(scores, settings.weights)[:settings.top], 1)}
    result = []
    for name in names:
        if name in selected:
            decision = Decision(name, 'selected', rank=selected[name])
        elif name in problems:
            decision = Decision(name, 'unreadable', problems[name])
        elif name in reasons:
            decision = Decision(name, reasons[name])
        elif best_of.get(name, name) != name:
            decision = Decision(name, 'similar', represented_by=best_of[name])
        else:
            decision = Decision(name, 'below top')
        result.append(decision)
    return result
