"""Which photos show the same shot.

  • GLOBAL grouping: every photo is compared with the best photo of every group,
    so a burst is found however far apart its photos are in the list.
  • The signature combines an average hash with a horizontal and a vertical
    difference hash (192 bits in total).
  • Photos taken within `burst_seconds` of each other need less similarity, so a
    fast burst with a moving subject still becomes one group.
  • If the similarity is borderline, ORB features have to confirm it.
  • The sharpest photo of a group represents it.

The functions measure one photo. The class compares what they measured, and
doesn't open any file itself.
"""

import logging
import time
from dataclasses import dataclass
from typing import List, Optional

import cv2
import numpy as np
from PIL import Image

from . import images
from .dates import exif_date

logger = logging.getLogger(__name__)

# Lookup table: number of set bits in each byte value 0..255. Used to compute
# Hamming distance between packed signatures with a single vectorized indexing
# + sum, instead of a Python loop over groups.
_POPCOUNT = np.array([bin(i).count('1') for i in range(256)], dtype=np.uint16)

_SIGNATURE_BITS = 192


# --------------------------------------------------------------------------- #
#  Measuring one photo
# --------------------------------------------------------------------------- #
def signature_and_date(path):
    """(192-bit perceptual signature: ahash(64) + dhash_h(64) + dhash_v(64),
    capture date as written in the EXIF data). Either is None if there is none.
    With another date, such as the file's, photos copied or exported together
    would look like one burst."""
    try:
        img = images.open_image_pil(path)
    except Exception as e:           # each image library raises its own kinds
        logger.warning(f"Signature failed for {path}: {e}")
        return None, None
    with img:
        date = exif_date(img)
        try:
            img = img.convert('L')
            # average hash: 8x8
            a = np.asarray(img.resize((8, 8), Image.BILINEAR), dtype=np.float32)
            ahash = (a > a.mean()).flatten()
            # difference hash horizontal: 9x8 -> compare adjacent cols
            dh = np.asarray(img.resize((9, 8), Image.BILINEAR), dtype=np.float32)
            dhash_h = (dh[:, 1:] > dh[:, :-1]).flatten()
            # difference hash vertical: 8x9 -> compare adjacent rows
            dv = np.asarray(img.resize((8, 9), Image.BILINEAR), dtype=np.float32)
            dhash_v = (dv[1:, :] > dv[:-1, :]).flatten()
        except Exception as e:
            logger.warning(f"Signature failed for {path}: {e}")
            return None, date
    return np.concatenate([ahash, dhash_h, dhash_v]).astype(bool), date


def capture_time(date) -> Optional[float]:
    """An EXIF date in seconds, or None. Depends on the computer's time zone,
    so only the text is saved."""
    try:
        return time.mktime(time.strptime(date, "%Y:%m:%d %H:%M:%S"))
    except (TypeError, ValueError, OverflowError):
        return None


def orb_features(path):
    """(number of keypoints, descriptors or None), or None if unreadable."""
    img = images.imread_gray(path)   # RAW-aware
    if img is None:
        return None
    h = img.shape[0]
    if h > 480:
        img = cv2.resize(img, None, fx=480 / h, fy=480 / h)
    keypoints, descriptors = cv2.ORB_create(nfeatures=300).detectAndCompute(img, None)
    return len(keypoints), descriptors


# --------------------------------------------------------------------------- #
#  Comparing photos
# --------------------------------------------------------------------------- #
@dataclass
class Cluster:
    best: str                 # the photo that represents the group
    sharpness: float          # of the best photo
    members: list             # names, in the order in which they were added
    left_out: bool            # has only photos that can't be selected


class FastBatchDeduplicator:
    """Groups photos by similarity, one photo at a time."""

    def __init__(self, threshold=0.80, features=lambda name: None, burst_seconds=3.0,
                 orb_confirm=0.30):
        # threshold is on a 0..1 similarity scale (1.0 == identical)
        self.threshold = float(threshold)
        self.burst_seconds = burst_seconds
        # Supplies what orb_features() returned for a photo.
        self.features = features
        # ORB inlier ratio required to CONFIRM a medium-similarity merge.
        # Protects distinct scenes that merely share a low-res hash.
        self.orb_confirm = orb_confirm
        self._matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        self._features = {}          # the best photo of a group is often needed again
        self.clusters: List[Cluster] = []
        self.group_of = {}           # name: its Cluster
        self.set_aside = set()       # names of the photos that were added as left out
        self.sharpness = {}          # name: the sharpness it was added with
        # Vectorized matching state, parallel to self.clusters[:self._count]:
        #   _rep_bits  (cap, 24) uint8   — packed signatures of the best photos
        #   _rep_ts    (cap,)    float64 — capture time (nan if unknown)
        #   _rep_valid (cap,)    bool    — False where there is no signature
        self._rep_bits = np.zeros((0, _SIGNATURE_BITS // 8), dtype=np.uint8)
        self._rep_ts = np.zeros(0, dtype=np.float64)
        self._rep_valid = np.zeros(0, dtype=bool)
        self._count = 0

    def _orb_similarity(self, a, b) -> float:
        """Borderline confirmation only. Returns inlier ratio 0..1."""
        for name in (a, b):
            if name not in self._features:
                self._features[name] = self.features(name) or (0, None)
        (n1, d1), (n2, d2) = self._features[a], self._features[b]
        if d1 is None or d2 is None or len(d1) == 0 or len(d2) == 0:
            return 0.0
        good = sum(1 for m in self._matcher.match(d1, d2) if m.distance < 40)
        return good / max(min(n1, n2), 1)

    def _ensure_capacity(self):
        """Grow the parallel arrays (amortized doubling) if full."""
        cap = len(self._rep_bits)
        if self._count < cap:
            return
        more = max(64, cap)
        self._rep_bits = np.concatenate(
            [self._rep_bits, np.zeros((more, self._rep_bits.shape[1]), dtype=np.uint8)])
        self._rep_ts = np.concatenate([self._rep_ts, np.full(more, np.nan)])
        self._rep_valid = np.concatenate([self._rep_valid, np.zeros(more, dtype=bool)])

    def _represent(self, i, packed, ts):
        """The matching row of group i: that of its best photo."""
        self._rep_valid[i] = packed is not None
        if packed is not None:
            self._rep_bits[i] = packed
        self._rep_ts[i] = ts if ts is not None else np.nan

    def add_photo(self, name, sharpness, signature, ts, left_out=False) -> bool:
        """Put ONE photo in a group. Compares it with the best photo of every
        group at once (one NumPy XOR + popcount), so the time grows about
        linearly with the number of groups.

        Add the photos that can be selected first. A photo that is `left_out`
        can join their groups, but never represents one of them.

        Returns True if the photo started a new group."""
        packed = None if signature is None else np.packbits(signature)
        if left_out:
            self.set_aside.add(name)
        self.sharpness[name] = sharpness
        found = self._find(name, packed, ts)
        if found is None:
            self._ensure_capacity()
            self._represent(self._count, packed, ts)
            self.clusters.append(Cluster(name, sharpness, [name], left_out))
            self.group_of[name] = self.clusters[-1]
            self._count += 1
            return True
        c = self.clusters[found]
        c.members.append(name)
        self.group_of[name] = c
        if sharpness > c.sharpness and left_out == c.left_out:
            c.best, c.sharpness = name, sharpness
            self._represent(found, packed, ts)
        return False

    def standing(self, cluster, included=()):
        """The photos that stand for a group which can be selected: those that the user
        `included`, in the order in which they were added, or else its best one. A photo that
        was added as left out never stands for it. Changes nothing in the groups: new photos
        are still compared with the best one."""
        return [name for name in cluster.members
                if name in included and name not in self.set_aside] or [cluster.best]

    def size(self, cluster):
        """How many photos that can be selected a group has."""
        return sum(name not in self.set_aside for name in cluster.members)

    def kept(self, included=()):
        """The photos that stand for the groups, in the order of the groups."""
        return [name for c in self.clusters if not c.left_out
                for name in self.standing(c, included)]

    def keys(self, included=()):
        """{name: the first photo that stands for its group}, for every photo that has one."""
        return {name: self.standing(c, included)[0] if not c.left_out else c.best
                for name, c in self.group_of.items()}

    def _find(self, name, packed, ts):
        """The index of the group that the photo belongs to, or None."""
        # No groups yet, or this photo has no signature → it can't match.
        if self._count == 0 or packed is None:
            return None
        burst_thresh = max(0.62, self.threshold - 0.12)
        # At/above this hash similarity the frames are effectively identical;
        # merge with no further checks. Below it, a merge must be justified.
        hard_merge = max(0.92, self.threshold)

        n = self._count
        # Vectorized Hamming distance: XOR packed bytes, popcount, sum per row.
        dist = _POPCOUNT[self._rep_bits[:n] ^ packed].sum(axis=1)
        sims = 1.0 - dist / float(_SIGNATURE_BITS)

        # Per-group bar: relaxed for EXIF-timed bursts, strict otherwise.
        if ts is not None:
            time_close = (~np.isnan(self._rep_ts[:n])) & \
                         (np.abs(self._rep_ts[:n] - ts) <= self.burst_seconds)
        else:
            time_close = np.zeros(n, dtype=bool)
        bar = np.where(time_close, burst_thresh, self.threshold)
        cand = (sims >= bar) & self._rep_valid[:n]
        if not cand.any():
            return None

        # Best candidate by hash similarity.
        cand_idx = np.nonzero(cand)[0]
        best = int(cand_idx[np.argmax(sims[cand_idx])])
        if sims[best] >= hard_merge or time_close[best]:
            return best                        # near-identical, or a timed burst
        # Medium hash similarity from a non-burst pair is exactly the case
        # that wrongly dropped beautiful, distinct scenes. Confirm ONLY the
        # single best candidate with ORB (instead of every candidate).
        if self._orb_similarity(name, self.clusters[best].best) >= self.orb_confirm:
            return best
        return None
