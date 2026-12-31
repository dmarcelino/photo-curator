#!/usr/bin/env python3
"""
Photo Curator v3 — full pipeline (Cull · Dedup · Rank · Finish)
=============================================================================
v3 combines v2's proven Cull and Dedup steps with the advanced, magazine-style
Ranking Studio:

  1 · CULL   contrast-normalized sharpness (haze/night/low-contrast shots are
             kept; only true blur is flagged). Per-photo Sharp/Blurry override.
  2 · DEDUP  global perceptual-hash clustering (FastBatchDeduplicator) — burst
             sequences collapse to their sharpest frame.
  3 · RANK   the advanced engine (curator.ranking) with LIVE weight sliders,
             per-photo radar + sub-score breakdown, and non-destructive
             Remove/Restore from both the grid and the lightbox.
  4 · FINISH the same TOP N, for improving and exporting it. It can suggest
             closer crops, and brighter versions of photos with dark faces.
             Both only apply to exports, and only after the user accepted them.

PEOPLE is separate from these steps: it shows who is in which photos of the
folder, and needs a model file that is downloaded if the user asks for it. With
People Coverage, which is off by default, Rank also looks for people and selects
photos so that everyone appears.

Steps feed each other: Rank uses Dedup survivors if present, else Cull
survivors, else the whole folder. "Blurry" and "duplicate" are only labels: the
photo folder is never written to.

Pure cv2 / numpy / Pillow + Flask. Offline, except for that download. Port 5014.
"""

import os
import json
import time
import hashlib
import logging
import threading
import subprocess
import uuid
from collections import deque
from contextlib import contextmanager
from itertools import islice
from pathlib import Path
from dataclasses import asdict
from functools import partial
from typing import Callable, NamedTuple
from urllib.parse import quote

from flask import Flask, render_template_string, request, jsonify, send_file, abort
from PIL import Image, ImageOps

from curator import (bodies, coverage, dates, decide, export, faces, folders, images, models,
                     paths)
from curator.brighter import a_little
from curator.decide import CATEGORIES, weighted_overall
from curator.export import PROFILES, dated_name, export_photos, output_problem, write_preview
from curator.folders import IMG_EXTS, fmt_of, folder_problem, ftype_label, list_images
from curator.images import (HAS_HEIF, HAS_RAWPY, is_heif, is_raw, needs_jpeg_preview,
                            open_image_pil)
from curator.measure import CHANGED
from curator.models import IncludedError, ModelError
from curator.people import everyone, without_ignored
from curator.pipeline import DEFAULT_WEIGHTS, Analysis, Settings, to_apply, with_everyone
from curator.store import (TIERS, Photo, StoreError, damaged_files, delete_measured, notice,
                           open_store)
from curator.workers import Stopped

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)

# macOS reserves port 5000 for the AirPlay Receiver (returns HTTP 403).
# Default to 5014 ('50mm f/1.4'). Override with PHOTOCURATOR_PORT if needed.
PORT = int(os.environ.get('PHOTOCURATOR_PORT', '5014'))

# Addresses we accept in the headers Host and Origin. A DNS-rebinding attacker's
# page reaches us with the attacker's domain in the Host header, not one of these,
# so it's rejected.
_ALLOWED_HOSTS = {f'127.0.0.1:{PORT}', f'localhost:{PORT}',
                  '127.0.0.1', 'localhost'}


@app.before_request
def _guard_request():
    """Block requests forged by a malicious web page (DNS rebinding / CSRF).

    A page on some other site, or one that another program serves on this
    computer, can make the browser fire requests at 127.0.0.1, but it cannot
    forge the Host header (the browser sets it from the rebound hostname) nor
    the Origin. We reject anything whose Host isn't our loopback address, or
    whose Origin, if there is one, isn't http:// and one of the same addresses.
    One of them has no port, so a page on port 80 of this computer is accepted."""
    host = (request.host or '').lower()
    if host not in _ALLOWED_HOSTS:
        abort(403)
    origin = request.headers.get('Origin')
    # Such as http://127.0.0.1:5014. It has no path, and `null` has neither scheme nor address.
    if origin:
        scheme, _, address = origin.lower().partition('://')
        if scheme != 'http' or address not in _ALLOWED_HOSTS:
            abort(403)


@app.after_request
def _security_headers(resp):
    resp.headers['X-Content-Type-Options'] = 'nosniff'
    resp.headers['X-Frame-Options'] = 'DENY'
    resp.headers['Referrer-Policy'] = 'no-referrer'
    resp.headers.setdefault(
        'Content-Security-Policy',
        # Everything comes from the app itself: the page makes no external requests.
        "default-src 'self'; img-src 'self' data: blob:; "
        "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'")
    return resp

if not HAS_RAWPY:
    logger.warning("=" * 64)
    logger.warning("rawpy is NOT installed — RAW files (CR2/CR3/NEF/ARW/DNG...)")
    logger.warning("will be IGNORED. Enable RAW support with:")
    logger.warning("    pip install rawpy")
    logger.warning("then restart Photo Curator.")
    logger.warning("=" * 64)
if not HAS_HEIF:
    logger.warning("=" * 64)
    logger.warning("pillow-heif is NOT installed — HEIC/HEIF files (iPhone")
    logger.warning("photos) will be IGNORED. Enable HEIC support with:")
    logger.warning("    pip install pillow-heif")
    logger.warning("then restart Photo Curator.")
    logger.warning("=" * 64)


# --------------------------------------------------------------------------- #
#  Security (v5)
#  The server only ever serves files that live inside a folder the user has
#  explicitly chosen (the current selection or a recent one). This stops a
#  crafted ?path= request from reading arbitrary files off the disk
#  (e.g. ../../etc/passwd or /Users/you/.ssh/id_rsa) via a malicious web page
#  pointed at 127.0.0.1.
# --------------------------------------------------------------------------- #
def _allowed_roots():
    """Resolved real paths the app is permitted to read from: the current
    folder plus any recently-used folders."""
    roots = []
    cur = state.get('folder')
    if cur:
        roots.append(cur)
    roots.extend(load_recents())
    out = []
    for r in roots:
        try:
            out.append(os.path.realpath(r))
        except Exception:
            continue
    return out


def _safe_image_path(raw):
    """Resolve a user-supplied ?path= to a real file and confirm it is an
    allowed image inside an allowed root. Returns a Path or None.

    realpath() collapses '..' and resolves symlinks, so neither path
    traversal nor a symlink planted in a watched folder can escape."""
    if not raw:
        return None
    try:
        real = os.path.realpath(raw)
        p = Path(real)
        if not p.is_file() or p.suffix.lower() not in IMG_EXTS:
            return None
    except (OSError, ValueError):            # no file can have such a path, or such a long name
        return None
    roots = _allowed_roots()
    if not roots:
        return None
    for root in roots:
        # Match the resolved file against each allowed root. The os.sep guard
        # prevents '/photos-evil' from matching an allowed '/photos'. A drive
        # root ('E:\\') already ends in one, so don't add a second.
        if real == root or real.startswith(root.rstrip(os.sep) + os.sep):
            return p
    return None


# The range of dates of a step: the start and the end as in curator/dates.py.
ALL_DATES = {'start': None, 'end': None}


# The fields of a step that say whether it runs, for which folder it was started, and how it
# ended: `outcome` is 'finished', 'stopped' or 'failed'. Only starting and ending a step writes
# them, except that a request to stop sets `cancel`.
NOT_RUNNING = {'running': False, 'cancel': False, 'started_for': None, 'outcome': None}


def _blank():
    """The fields that every step has. `src_folder` is the folder that its results are from."""
    return {**NOT_RUNNING, 'progress': 0, 'status': 'Idle', 'photos': [], 'range': ALL_DATES,
            'src_folder': None}


def _no_dates(folder=None):
    """What is known about when the photos in a folder were taken. Each reading gets a new one,
    so one that is still running for another folder can't add to it."""
    return {'folder': folder, 'running': False, 'cancel': False, 'done': 0, 'total': 0,
            'error': None, 'times': [], 'sessions': [], 'undated': 0}


def _no_search():
    """What was found for one ranking when looking for improvements: the crops to suggest,
    {name: its Crops}, and the names of the photos that were searched for them, and the same for
    brighter versions, {name: its Brighter}. Each ranking gets a new one."""
    return {'suggested': {}, 'searched': set(), 'brighter': {}, 'brighter_searched': set()}


# The complete entry of each step in `state`, as it is before the step has run. A new one each
# time, because the lists and sets in it are changed. `complete` says whether a later step can
# build on the results.

def _new_cull():
    return {**_blank(), 'sharp': 0, 'soft': 0, 'blurry': 0, 'sharp_paths': [], 'unread': [],
            'complete': False}


def _new_dedup():
    """`outdated` says whether the photos that Cull keeps changed since then."""
    return {**_blank(), 'groups': 0, 'kept_paths': [], 'grouping': None, 'complete': False,
            'outdated': False}


def _new_rank():
    """`scores` are of the photos that can be in the TOP N, `left_out` of the others. `people` is
    what People Coverage needs, once it is complete, and `covered` the last selection made with
    it. `photos` has each Photo by its name. `crops` and `brighter` have what the user accepted,
    {name: box} and {name: Brighter}, and `kept` the names of the photos that the user keeps as
    they are. `cull_changed` says whether the user changed since then which photos Cull keeps, and
    `complete` whether all of `scores` are there."""
    return {**_blank(), 'scores': [], 'left_out': [], 'total': 0, 'people': None, 'covered': None,
            'photos': {}, 'crops': {}, 'brighter': {}, 'kept': set(), 'search': _no_search(),
            'cull_changed': False, 'complete': False}


def _new_finish():
    return _blank()


def _new_people():
    """`found`: {name: (its Photo, its Faces)}, replaced as a whole when a run ends. `ignored`:
    {name: the numbers of its faces that the user ignores}, too."""
    return {**_blank(), 'found': {}, 'ignored': {}}


# The steps that the page starts with /api/run/, in this order.
NEW_ENTRY = {'cull': _new_cull, 'dedup': _new_dedup, 'rank': _new_rank, 'finish': _new_finish,
             'people': _new_people}
STEPS = tuple(NEW_ENTRY)


def _initial_state():
    return {
        'folder': None,
        'weights': dict(DEFAULT_WEIGHTS),
        'topn': 50,
        'excluded': set(),          # paths of photos removed in Rank: the next one moves up
        'taken_out': set(),         # and in Finish: nothing takes their place
        'people_coverage': False,
        'alike': faces.CURRENT.alike,
        'suggest_crops': False,
        'suggest_brighter': False,
        'dates': _no_dates(),
        **{step: NEW_ENTRY[step]() for step in STEPS},
        'export': {'running': False, 'progress': 0, 'status': 'Idle', 'result': None},
        # The download for People. `error` says why the last one failed.
        'install': {'running': False, 'progress': 0, 'status': 'Idle', 'error': None},
    }


# What the app remembers while it runs. It is changed, but never replaced by another one.
state = _initial_state()


def reset_state():
    """Forget everything, as if the app had just started. Each test begins with this."""
    state.update(_initial_state())


# --------------------------------------------------------------------------- #
#  Helpers
# --------------------------------------------------------------------------- #
def _thumb_cache_path(image_path):
    p = Path(image_path)
    try:
        mtime = p.stat().st_mtime
    except OSError:
        mtime = 0
    # The trailing version tag invalidates old cached thumbnails when the
    # thumbnail logic changes (v2 = EXIF orientation applied).
    key = hashlib.md5(f"{image_path}:{mtime}:v2".encode()).hexdigest()
    return paths.cache_folder() / f"{key}.jpg"


def _write_whole(out, write):
    """Let `write` make a file, and only then give it its name, so that no other request gets
    half of it."""
    part = out.with_name(f'{out.stem}_{uuid.uuid4().hex}.part')
    try:
        write(part)
        os.replace(part, out)
    finally:
        part.unlink(missing_ok=True)


def make_thumb_file(image_path, size=300):
    out = _thumb_cache_path(image_path)
    if out.exists():
        return out
    try:
        img = open_image_pil(image_path)   # RAW-aware (uses embedded preview)
        img.draft('RGB', (size * 2, size * 2))
        # Honor the EXIF orientation flag so portrait photos aren't shown
        # sideways in thumbnails (the full-size view already auto-rotates).
        img = ImageOps.exif_transpose(img)
        img = img.convert('RGB')
        img.thumbnail((size, size), Image.Resampling.BILINEAR)
        _write_whole(out, lambda part: img.save(part, format='JPEG', quality=80))
        return out
    except Exception as e:
        logger.warning(f"thumb fail {image_path}: {e}")
        return None


def thumb_url(image_path):
    # The &v tag busts the BROWSER's HTTP cache when thumbnail logic changes
    # (v2 = EXIF orientation applied). Without it, the browser keeps serving the
    # previously-cached (sideways) thumbnail for the same URL.
    return '/api/thumb?path=' + quote(str(image_path)) + '&v=2'


def load_recents():
    """The paths of the recent folders. An empty list if there is no file, or if it can't be read
    or has something else in it."""
    try:
        recents = json.loads(paths.recents_file().read_text())
    except (OSError, ValueError, RecursionError):      # not JSON, not even text, or nested too deeply
        return []
    return [r for r in recents if isinstance(r, str)] if isinstance(recents, list) else []


def save_recent(folder):
    recents = [r for r in load_recents() if r != folder]
    recents.insert(0, folder)
    try:
        paths.recents_file().write_text(json.dumps(recents[:8]))
    except (OSError, ValueError) as e:
        logger.warning(f"save recents fail: {e}")


# DCIM folder-name hints -> camera brand label shown on the SD shortcut.
_BRAND_HINTS = (('CANON', 'Canon'), ('EOS', 'Canon'),
                ('NIKON', 'Nikon'), ('NCD', 'Nikon'), ('NCZ', 'Nikon'),
                ('MSDCF', 'Sony'), ('SONY', 'Sony'),
                ('FUJI', 'Fujifilm'), ('OLYMP', 'Olympus'), ('OMSYS', 'OM System'),
                ('PANA', 'Panasonic'), ('LUMIX', 'Panasonic'),
                ('PENTX', 'Pentax'), ('RICOH', 'Ricoh'), ('LEICA', 'Leica'),
                ('GOPRO', 'GoPro'), ('APPLE', 'iPhone'), ('DJI', 'DJI'))


def _brand_of(name):
    up = name.upper()
    for key, brand in _BRAND_HINTS:
        if key in up:
            return brand
    return None


def _has_images(d):
    """True if the directory directly contains at least one supported image
    (JPEG or RAW). Cheap: stops at the first hit."""
    try:
        for e in os.scandir(d):
            if (e.is_file() and not e.name.startswith('.')
                    and Path(e.name).suffix.lower() in IMG_EXTS):
                return True
    except OSError:
        pass
    return False


def _sd_roots():
    """Mount points that may hold a camera card, per OS.

    Windows: only drives the OS reports as removable or fixed (a USB card
    reader shows up as either) — probing all of A:..Z: blindly can stall on
    empty optical or disconnected network drives.
    macOS: /Volumes/*.  Linux: /media/<user>/*, /run/media/<user>/*,
    /media/* and /mnt/*.
    """
    roots = []
    if os.name == 'nt':
        import ctypes
        k32 = ctypes.windll.kernel32
        mask = k32.GetLogicalDrives()
        for i in range(26):
            if not (mask >> i) & 1:
                continue
            letter = '%s:\\' % chr(65 + i)
            if k32.GetDriveTypeW(letter) in (2, 3):  # removable, fixed
                roots.append(Path(letter))
    else:
        user = os.environ.get('USER') or os.environ.get('LOGNAME') or ''
        bases = [Path('/Volumes')]
        if user:
            bases += [Path('/media') / user, Path('/run/media') / user]
        bases += [Path('/media'), Path('/mnt')]
        seen = set()
        for base in bases:
            try:
                if not base.is_dir():
                    continue
                for vol in sorted(base.iterdir()):
                    if vol.name.startswith('.') or not vol.is_dir():
                        continue
                    if str(vol) not in seen:
                        seen.add(str(vol))
                        roots.append(vol)
            except OSError:
                continue
    return roots


def detect_sd_cards(volumes_root=None):
    """Find camera folders on mounted cards for ALL brands.
    Every camera writes to DCIM/<something> (Canon 100CANON, Nikon 100NIKON,
    Sony 100MSDCF, Fuji 100_FUJI, ...). We list each DCIM subfolder that
    actually holds supported images (JPEG or RAW), look one level deeper for
    cameras that nest by date, skip hidden/junk entries, and label the brand.
    Returns [{'path': ..., 'brand': 'Nikon'|None}, ...]."""
    found = []
    if volumes_root is None:
        roots = _sd_roots()
    else:
        _vr = Path(volumes_root)
        roots = sorted(_vr.iterdir()) if _vr.is_dir() else []
    for vol in roots:
        dcim = vol / 'DCIM'
        if not dcim.is_dir():
            continue
        added = False
        try:
            subs = sorted(d for d in dcim.iterdir() if d.is_dir()
                          and not d.name.startswith('.')
                          and d.name.upper() != 'MISC')
        except OSError:
            continue
        for d in subs:
            if _has_images(d):
                found.append({'path': str(d), 'brand': _brand_of(d.name)})
                added = True
                continue
            # One level deeper — some cameras nest by date inside DCIM/<dir>.
            try:
                deeper = sorted(x for x in d.iterdir() if x.is_dir()
                                and not x.name.startswith('.'))
            except OSError:
                deeper = []
            for dd in deeper:
                if _has_images(dd):
                    found.append({'path': str(dd),
                                  'brand': _brand_of(d.name) or _brand_of(dd.name)})
                    added = True
        if not added and _has_images(dcim):
            found.append({'path': str(dcim), 'brand': None})
    return found


def native_folder_dialog(prompt="Select a folder", allow_new=False):
    """Ask for a folder with the system's own dialog; None if cancelled. With
    `allow_new`, the user can also create one (macOS always allows it)."""
    try:
        if os.name == 'nt':
            ps = (
                # Else accented folder names arrive in the console code page.
                "[Console]::OutputEncoding = [Text.Encoding]::UTF8;"
                "Add-Type -AssemblyName System.Windows.Forms;"
                "$d = New-Object System.Windows.Forms.FolderBrowserDialog;"
                f"$d.Description = '{prompt}';"
                f"$d.ShowNewFolderButton = ${'true' if allow_new else 'false'};"
                "if ($d.ShowDialog() -eq 'OK') { Write-Output $d.SelectedPath }"
            )
            out = subprocess.run(
                ['powershell', '-NoProfile', '-STA', '-Command', ps],
                capture_output=True, encoding='utf-8-sig', timeout=300,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            path = out.stdout.strip()
            if path:
                return str(Path(path))  # 'E:\\' must keep its backslash
            return None
        script = f'POSIX path of (choose folder with prompt "{prompt}")'
        out = subprocess.run(['osascript', '-e', script],
                             capture_output=True, text=True, timeout=120)
        path = out.stdout.strip()
        if path:
            return path.rstrip('/')
    except Exception as e:
        logger.warning(f"folder dialog fail: {e}")
    return None


# --------------------------------------------------------------------------- #
#  DATES
# --------------------------------------------------------------------------- #
_dates_lock = threading.Lock()


def run_dates(s, folder):
    """Find out when the photos in a folder were taken, into `s`, for the slider in Cull. Runs
    next to any step, and measures and saves nothing."""
    def watch(done, total, photo):
        if s['cancel']:
            raise Stopped
        s.update(done=done, total=total)

    try:
        photos = []
        for path in list_images(folder):
            try:
                info = path.stat()
            except OSError:                  # gone since the folder was listed
                continue
            photos.append(Photo(path, info.st_size, info.st_mtime_ns))
        taken = dates.read(photos, watch)
        times = sorted(filter(None, taken.values()))
        s.update(times=times, sessions=[asdict(x) for x in dates.sessions(times)],
                 undated=len(taken) - len(times), done=len(taken), total=len(taken))
    except Stopped:
        pass
    except Exception as e:
        logger.warning(f"reading the dates failed: {e}", exc_info=True)
        s['error'] = f"The dates of the photos can't be read: {getattr(e, 'strerror', None) or e}"
    finally:
        s['running'] = False


def _asked_range(data):
    """(the range of dates in a request, None), or (None, why it can't be used)."""
    asked = {}
    for key in ALL_DATES:
        value = data.get(key)
        try:
            asked[key] = None if value is None else dates.limit(value, end=key == 'end')
        except (TypeError, ValueError):
            return None, f'The {key} of the dates is not a date with a time'
    if None not in asked.values() and asked['start'] > asked['end']:
        return None, 'The start of the dates is after their end'
    return asked, None


# --------------------------------------------------------------------------- #
#  STARTING AND ENDING A STEP
# --------------------------------------------------------------------------- #
# Held while a step is claimed, and while face data is deleted. Not while a model is loaded, so a
# second start is refused at once.
_run_lock = threading.Lock()


class Refused(Exception):
    """A step can't be started. `answer` is what the page gets, with this HTTP status."""

    def __init__(self, error, status=400, **more):
        super().__init__(error)
        self.answer, self.status = {'error': error, **more}, status


def claim(step, folder, prepare=lambda: None):
    """Let a step count as running, or raise Refused if one runs. From now on, a request to stop
    it is kept. Returns what `prepare` returns, which can refuse the start too, and how the
    fields were before."""
    with _run_lock:
        for other in STEPS:
            if state[other]['running']:
                raise Refused(f'{other.capitalize()} is still running. Wait for it, or stop it '
                              'first', 409, running=other, folder=state[other]['started_for'])
        prepared, before = prepare(), {field: state[step][field] for field in NOT_RUNNING}
        state[step].update(running=True, cancel=False, started_for=str(folder), outcome=None)
    return prepared, before


def empty(step, folder, selected=None):
    """Forget the last results of a claimed step. `selected` is the range of dates that is
    selected on the page, or None for all. It only counts if there is no range_from() an earlier
    step. A request to stop stays."""
    new = {field: value for field, value in NEW_ENTRY[step]().items() if field not in NOT_RUNNING}
    new.update(src_folder=str(folder), status='Scanning…' if step == 'cull' else 'Preparing…')
    if step != 'finish':                     # which has its photos from the ranking
        new['range'] = _range_for(step, folder, selected)
    if step != 'rank':
        state[step].update(new)
        return
    with _ranking_lock:
        state['rank'].update(new)
        state['excluded'], state['taken_out'] = set(), set()


def start_step(step, folder, data):
    """Start a step with the settings in `data`, or raise Refused. The order matters: a Stop
    counts from the claim on, also while the models are loaded, and a start that is refused
    because of a model leaves the last results as they were."""
    (work, needed, selected), before = claim(step, folder, lambda: _asked(step, folder, data))
    try:
        try:
            loaded = [models.load(entry) for entry in needed]
        except ModelError as e:
            raise Refused(_people_refusal() if step != 'finish' else
                          ' '.join(suggestion_problems(*needed)) or f'{e}.')
        empty(step, folder, selected)
        before['outcome'] = None             # it was about the results that are gone now
        threading.Thread(target=work, args=loaded, daemon=True).start()
    except BaseException:                    # or no step could be started any more
        with _run_lock:
            state[step].update(before)
        raise


def _asked(step, folder, data):
    """Remember what a request to start a step says. Returns what the thread has to call, with
    the loaded models of the entries that come next, and the range of dates that is selected."""
    if step == 'finish':                     # its folder and its dates are those of the ranking
        problem = _take_options(data) or finish_problem(folder)
        if problem:
            raise Refused(problem)
        needed = [faces.FINDER] + ([bodies.CURRENT] if state['suggest_crops'] else [])
        return partial(run_finish, dict(state['rank']), [p['name'] for p in build_topn()],
                       look_for_brighter=state['suggest_brighter']), needed, None
    selected, problem = _asked_range(data)
    if problem and not range_from(step, folder):
        raise Refused(problem)
    state['folder'] = folder
    if folder and Path(folder).is_dir():
        save_recent(folder)
    if step == 'cull':
        return partial(run_cull, folder, float(data.get('opt') or 1.0),
                       bool(data.get('adaptive', True)),
                       bool(data.get('rescue', True))), [], selected
    if step == 'people':
        return partial(run_people, folder, faces.CURRENT), [faces.CURRENT], selected
    how = data.get('ftype', 'all'), data.get('pair', 'both')
    if step == 'dedup':
        return partial(run_dedup, folder, float(data.get('opt') or 0.8), *how), [], selected
    problem = _take_options(data)
    if problem:
        raise Refused(problem)
    needed = [faces.CURRENT] if state['people_coverage'] else []
    return partial(run_rank, folder, *how), needed, selected


@contextmanager
def _ending(step):
    """Around the work of a step: whatever ends it, it no longer runs afterwards, and `outcome`
    says how it ended. An error gets into its status. After a Stop, the step has said itself how
    far it got. A step that had nothing to do has finished, but that doesn't make it `complete`."""
    s, outcome = state[step], 'failed'
    try:
        yield
        outcome = 'finished'
    except Stopped:
        outcome = 'stopped'
    except Exception as e:
        logger.error(f"{step} failed: {e}", exc_info=True)
        s['status'] = f"Error: {e}"
    finally:
        s['outcome'] = outcome               # first: who sees that it ended also sees how
        s['running'] = False


# --------------------------------------------------------------------------- #
#  CULL
# --------------------------------------------------------------------------- #
# Held while Cull reads the marks and publishes its list with them, and while a mark is saved and
# shown. So the list never lacks a mark that was made meanwhile. Only the saved data is used while
# it is held, and no other lock of this file is taken.
_marks_lock = threading.Lock()


def _badge_for(tier, star):
    if tier == 'sharp':
        return 'Sharp', 'good'
    if tier == 'soft':
        return ('Soft ★' if star else 'Soft'), 'soft'
    return 'Blurry', 'bad'


def _duration(sec):
    sec = int(max(0, sec)); h, r = divmod(sec, 3600); m, s_ = divmod(r, 60)
    return f"{h}h{m:02d}m" if h else (f"{m}m{s_:02d}s" if m else f"{s_}s")


class _Clock:
    """Elapsed and remaining time of a step."""

    def __init__(self):
        self.start = time.time()

    def elapsed(self):
        return _duration(time.time() - self.start)

    def eta(self, done, total):
        return _duration((time.time() - self.start) / max(done, 1) * (total - done))


# A first look at a photo finds the faces. The later ones take about half as long, because the
# computer still has the file in memory: 0.4 to 0.5, measured with photos of 40 megapixels
# from a memory card.
_LATER_LOOK = 0.5


class _Pace:
    """The remaining time of a search, counted in first looks. Only photos that have to be
    measured count, because those with saved results take no time, and only the last ones say
    how long the others take."""

    def __init__(self, at_once):
        self.at_once, self.took = at_once, deque(maxlen=20)
        self.done, self.began, self.look = 0, None, 0

    def next(self, look):
        """The next photo begins. `look` is 1 or _LATER_LOOK, or 0 if it has saved results."""
        now = time.time()
        if self.look:
            self.took.append((now - self.began) / self.look)
            self.done += self.look
        self.began, self.look = now, look

    def eta(self, left):
        """For the status, with the number of looks that are left. Nothing at first: photos are
        measured at the same time, so the first one alone says little."""
        if len(self.took) < self.at_once:
            return ''
        return f" · ETA {_duration(sum(self.took) / len(self.took) * left)}"


def _say(s, text):
    """Set the status of a step. What the user has to know about the saved data
    stays with it, because a step can be over before anyone has read it."""
    warning = notice()
    s['status'] = f"{text} · ⚠️ {warning}" if warning else text


def _files(names):
    """'2 files: a.jpg, b.jpg'"""
    more = f" and {len(names) - 3} more" if len(names) > 3 else ''
    return f"{len(names)} file{'s' if len(names) > 1 else ''}: {', '.join(names[:3])}{more}"


def _changed(analysis):
    names = [name for name, reason in analysis.problems.items() if reason == CHANGED]
    return f" · measured again next time, because it changed: {_files(names)}" if names else ''


def _unread(analysis):
    names = [name for name, reason in analysis.problems.items() if reason != CHANGED]
    return f" · couldn't read {_files(names)}" if names else ''


def _is_complete(step, folder):
    s = state[step]
    return s['complete'] and s['src_folder'] == str(folder)


def _usable_dedup(folder):
    """Whether Rank can build on the last Dedup."""
    dedup = state['dedup']
    return (_is_complete('dedup', folder) and bool(dedup['kept_paths'])
            and not dedup['outdated'])


def range_from(step, folder):
    """The earlier step whose range of dates this step has to use for the folder, or None if it
    uses the one that is selected on the page. With another range than Cull had, photos that
    Cull never saw could get into the TOP N."""
    if step != 'cull' and _is_complete('cull', folder):
        return 'cull'
    return 'dedup' if step == 'rank' and _usable_dedup(folder) else None


def _range_for(step, folder, selected):
    source = range_from(step, folder)
    return dict(state[source]['range'] if source else selected or ALL_DATES)


def _narrow(analysis, s):
    """Leave out the photos outside the range. Returns whether the step can go on."""
    def watch(done, total, photo):
        if s['cancel']:
            _say(s, f"Stopped while reading when the photos were taken, at {done}/{total}")
            raise Stopped
        _say(s, f"Reading when the photos were taken ({done+1}/{total})")

    analysis.narrow(watch)
    if not analysis.photos and (analysis.outside or analysis.problems):
        what = 'No readable photo' if analysis.problems else 'No photo'
        _say(s, f'{what} in this folder was taken in the selected dates, so nothing was measured'
                f'{_unread(analysis)}')
        return False
    return True


def run_cull(folder, strictness, adaptive, rescue_on):
    """Only start_step() starts this, like the function of every step. It has claimed the step and
    emptied its entry before, which also has the range of dates."""
    s, clock, last_shown = state['cull'], _Clock(), [0.0]
    with _ending('cull'):
        _outdate_dedup(folder)
        with open_store() as store:
            analysis = Analysis(store, folder, Settings(strictness=strictness, adaptive=adaptive,
                                                        rescue=rescue_on, **s['range']))
            if not _narrow(analysis, s):
                return

            def publish():
                photos, kept, count = [], [], dict.fromkeys(TIERS, 0)
                for name, (tier, star) in analysis.tiers().items():
                    path = str(analysis.photos[name].path)
                    count[tier] += 1
                    if tier != 'blurry':
                        kept.append(path)
                    badge, bt = _badge_for(tier, star)
                    photos.append({'name': name, 'path': path, 'thumb': thumb_url(path),
                                   'score': f"{analysis.culled[name]['sharpness']:.0f}",
                                   'badge': badge, 'badgeType': bt, 'tier': tier,
                                   'raw': is_raw(path), 'fmt': fmt_of(path), 'heic': is_heif(path),
                                   'kept': tier != 'blurry', 'rejected': tier == 'blurry'})
                # Newest-processed first in the live grid (no scrolling to bottom).
                # Only the display order is reversed; `kept` stays in capture order
                # so Dedup/Rank still receive survivors in their natural sequence.
                s['photos'] = photos[::-1]
                s.update(count)
                s['sharp_paths'] = kept   # kept = sharp + soft (flows to Dedup/Rank)

            def show():
                with _marks_lock:
                    publish()
                last_shown[0] = time.time()

            def tiers_text():
                k = (s['sharp'] + s['soft'] + s['blurry']) or 1
                return (f"Sharp {s['sharp']} ({s['sharp']/k*100:.0f}%) / "
                        f"Soft {s['soft']} ({s['soft']/k*100:.0f}%) / "
                        f"Blurry {s['blurry']} ({s['blurry']/k*100:.0f}%)")

            def summary():
                return (tiers_text()
                        + (f" · {len(analysis.marked)} marked by hand" if analysis.marked else '')
                        + _unread(analysis) + _changed(analysis))

            def watch(done, total, photo):
                # At most twice a second: with saved measurements, this is slower
                # than the step itself.
                if done and time.time() - last_shown[0] >= 0.5:
                    show()
                if s['cancel']:
                    show()
                    _say(s, f"Stopped at {done}/{total} · {summary()} · elapsed {clock.elapsed()}")
                    raise Stopped
                s['progress'] = int((done + 1) / total * 100)
                _say(s, f"Culling {photo.name} ({done+1}/{total}, {(done+1)/total*100:.0f}%) · "
                        f"{tiers_text()} · elapsed {clock.elapsed()} · ETA {clock.eta(done, total)}")

            analysis.cull(watch)
            show()
            s['progress'] = 100
            s['unread'] = list(analysis.problems)
            # Only now: a stopped Cull must not feed its partial list of keepers into Dedup/Rank.
            s['complete'] = True
            _say(s, f"Done in {clock.elapsed()} · {summary()}")


def _outdate_dedup(folder):
    """Cull's keepers in this folder changed, so Rank must not use a Dedup that was based on the
    old ones. After a mark by hand, that can be a Dedup that is still running."""
    if state['dedup']['src_folder'] == str(folder):
        state['dedup']['outdated'] = True


def _names_in(analysis, paths):
    """The names of those photos that are still in the folder. The user may have
    moved or deleted some since an earlier step listed them."""
    return [name for name in (Path(p).name for p in paths) if name in analysis.photos]


def _culled_names(analysis):
    """The photos that a COMPLETED Cull of this folder kept, or None. A stopped
    one, or one of another folder, must not silently shrink the input of the
    next step. A finished one counts even if it left nothing: all blurry."""
    if not _is_complete('cull', analysis.folder):
        return None
    kept = set(_names_in(analysis, state['cull']['sharp_paths']))
    return [name for name in analysis.photos if name in kept]


# --------------------------------------------------------------------------- #
#  DEDUP
# --------------------------------------------------------------------------- #
def run_dedup(folder, threshold, ftype='all', pair='both'):
    s = state['dedup']
    # Live-grid limits: rebuilding + shipping the full survivor list (and the
    # browser re-rendering every thumbnail) gets expensive past a few
    # thousand uniques. Cap the displayed thumbnails to the most recent
    # GRID_CAP and refresh on a time interval, not every Nth photo.
    GRID_CAP = 400
    REFRESH_SECS = 1.0
    clock, last_refresh = _Clock(), [0.0]
    with _ending('dedup'):
        with open_store() as store:
            analysis = Analysis(store, folder,
                                Settings(similarity=threshold, type=ftype or 'all', pairs=pair,
                                         **s['range']))
            if not _narrow(analysis, s):
                return
            names = _culled_names(analysis)
            if names is None:
                names = list(analysis.photos)
            # Honor the Cull file-type filter (RAW / JPG / specific format), and
            # collapse RAW+JPG pairs of the same frame (setting in Dedup panel).
            names, _, _ = decide.without_other_types(names, analysis.settings)
            if not names:
                _say(s, ('No images' if analysis.settings.type == 'all'
                         else f'No {ftype_label(ftype)} images to dedup') + _unread(analysis))
                return

            def path_of(name):
                return str(analysis.photos[name].path)

            def refresh(final=False):
                # During the live run, cap to the most-recent GRID_CAP so the browser
                # stays responsive. When finished, show ALL survivors so every kept
                # photo can be reviewed (rendered once, with lazy-loading images).
                # Each card knows how many frames collapsed into it → "Best of N".
                clusters = analysis.groups.clusters
                shown = clusters if final else clusters[-GRID_CAP:]
                s['photos'] = [
                    {'name': c.best, 'path': path_of(c.best), 'thumb': thumb_url(path_of(c.best)),
                     'score': f"{c.sharpness:.0f}", 'group': len(c.members),
                     'badge': 'KEPT', 'badgeType': 'good', 'kept': True}
                    for c in reversed(shown)]   # most-recently-kept first
                s['groups'] = len(clusters)
                last_refresh[0] = time.time()

            def watch(done, total, photo):
                unique = len(analysis.groups.clusters)
                if s['cancel']:
                    refresh(final=True)
                    s['kept_paths'] = [path_of(name) for name in analysis.best()]
                    _say(s, f"Stopped · {unique} unique of {done} "
                            f"({(unique/done*100) if done else 0:.0f}%) · elapsed {clock.elapsed()}")
                    raise Stopped
                if done and time.time() - last_refresh[0] >= REFRESH_SECS:
                    refresh()
                s['progress'] = int((done + 1) / total * 100)
                _say(s, f"Deduping {photo.name} ({done+1}/{total}) · "
                        f"{unique} unique ({unique/(done+1)*100:.0f}%) · "
                        f"elapsed {clock.elapsed()} · ETA {clock.eta(done, total)}")

            analysis.dedup(names, watch)
            refresh(final=True)
            kept = [path_of(name) for name in analysis.best()]
            s['kept_paths'] = kept
            s['grouping'] = analysis.groups     # Rank adds the photos that are left out
            s['complete'] = True   # full pass finished — survivors safe to chain
            s['progress'] = 100
            _say(s, f"Done in {clock.elapsed()} · {len(kept)} unique of {len(names)} "
                    f"({len(kept)/len(names)*100:.0f}%) · {len(names) - len(kept)} dupes"
                    f"{_unread(analysis)}{_changed(analysis)}")


# --------------------------------------------------------------------------- #
#  RANK
# --------------------------------------------------------------------------- #
# Held while the last ranking is read, and while Rank empties it to start again. So a request
# never gets a part of the old ranking and a part of the empty one. No other lock is taken
# while it is held.
_ranking_lock = threading.Lock()


def with_people(topn):
    """(what the selection is made from, and what with_everyone() returns) with People
    Coverage, or None if it is off or Rank hasn't looked for everyone yet. The page asks often, so
    the last result is kept until something changes."""
    s = state['rank']
    known = s['people']
    if not state['people_coverage'] or not known:
        return None
    removed = frozenset(state['excluded'])
    left_out = known['left_out'] | {Path(path).name for path in removed}
    made_from = (known, topn, state['alike'], left_out, dict(state['weights']), known['ignored'])
    last = s['covered']
    if last and last[0][0] is known and last[0][1:] == made_from[1:]:
        return last
    scores = [x for x in s['scores'] if x.path not in removed]
    others = s['left_out'] + [x for x in s['scores'] if x.path in removed]
    s['covered'] = result = (made_from, *with_everyone(
        scores, others, made_from[4], topn, known['groups'], left_out,
        {name: those for name, (_, those) in known['found'].items()}, known['sharpness'],
        state['alike'], known['ignored']))
    return result


def build_topn(topn=None):
    topn = topn or state['topn']
    rank_state, weights, excluded = state['rank'], state['weights'], state['excluded']
    covered = with_people(topn)
    if covered:
        by_name = {s.filename: s for s in rank_state['scores'] + rank_state['left_out']}
        top = [by_name[name] for name in covered[1].selected]     # at most `topn`
    else:
        top = decide.ranked([s for s in rank_state['scores'] if s.path not in excluded],
                            weights)[:topn]
    top = [s for s in top if s.path not in state['taken_out']]
    out = []
    for rank, s in enumerate(top, 1):
        ov = weighted_overall(s, weights)
        out.append({
            'name': s.filename, 'path': s.path, 'thumb': thumb_url(s.path),
            **improvements_of(s.filename), 'rank': rank, 'score': f"{ov:.1f}",
            'scores': {'composition': round(s.composition), 'technical': round(s.technical),
                       'sharpness': round(s.sharpness), 'color': round(s.color),
                       'aesthetic': round(s.aesthetic)},
            'detail': {'Rule of thirds': round(s.rule_of_thirds), 'Horizon level': round(s.horizon_level),
                       'Balance': round(s.balance), 'Exposure': round(s.exposure),
                       'Dynamic range': round(s.dynamic_range), 'Tonal range': round(s.tonal),
                       'White balance': round(s.white_balance), 'Noise (clean)': round(s.noise),
                       'Colorfulness': round(s.colorfulness), 'Color harmony': round(s.harmony)},
            'for_coverage': bool(covered) and s.filename in covered[1].chosen,
            'blurred_face': bool(covered) and s.filename in covered[1].blurred,
        })
    return out


WHY_MISSING = {coverage.NO_PLACE: 'No place left', coverage.BLURRED: 'Only face is blurred',
               coverage.LEFT_OUT: 'You left out their photos',
               coverage.UNREADABLE: "Photo couldn't be read",
               coverage.REMOVED: 'You removed them in Finish'}


def who_appears():
    """For the page: who appears in the TOP N, or why that isn't known. None without
    People Coverage, or if nothing was ranked."""
    s = state['rank']
    if not state['people_coverage'] or not (s['running'] or s['scores'] or s['left_out']):
        return None
    covered = with_people(state['topn'])
    if not covered:
        return {'applied': False, 'message': (
            'People are not taken into account yet.' if s['running'] else
            'People Coverage is not applied, because Rank has not looked for all people yet. '
            'Press Start in Rank to do it. What is done already is not done again.')}
    (known, *_), result, people, ignored = covered
    # A copy, because another request can change the set in the meantime.
    result = result.without({Path(path).name for path in frozenset(state['taken_out'])})

    def as_json(person, reason):
        face = max(person, key=lambda f: known['sharpness'].get(f.photo, {f.number: 0})[
            f.number])
        photo, _ = known['found'][face.photo]
        return {'name': photo.name, 'path': str(photo.path),
                'thumb': _face_url(photo, face.number), 'reason': reason}
    return {'applied': True, 'people': result.people, 'covered': result.covered,
            'missing': [as_json(people[person], WHY_MISSING[reason])
                        for person, reason in sorted(result.missing.items())],
            'ignored': [as_json(person, 'Ignored') for person in ignored]}


def improvements_of(name):
    """For the page: the crops and the brighter version of a ranked photo, and a thumbnail
    with everything that was accepted. Without any, there is nothing to say."""
    s = state['rank']
    result = {**crops_of(name), **brighter_of(name)}
    if name in s['crops'] or name in s['brighter']:
        result['accepted_thumb'] = _crop_url(s['photos'][name], 'used', _used_box(name))
    return result


def brighter_of(name):
    s = state['rank']
    accepted = s['brighter'].get(name)
    suggested = s['search']['brighter'].get(name) if state['suggest_brighter'] else None
    if not accepted and not suggested:
        return {}
    photo = s['photos'][name]
    those = [{'kind': kind, 'image': _brighter_url(photo, kind, how), 'accepted': how == accepted}
             for kind, how in _brighter_versions(suggested).items()]
    if accepted and not any(v['accepted'] for v in those):
        # From before the rules or the switch were changed. It stays as it is.
        those.append({'kind': 'accepted', 'accepted': True,
                      'image': _brighter_url(photo, 'accepted', accepted)})
    return {'brighter': {'accepted': bool(accepted), 'kept': name in s['kept'],
                         'before': _brighter_url(photo, 'before', None), 'versions': those}}


def crops_of(name):
    s = state['rank']
    accepted = s['crops'].get(name)
    suggested = s['search']['suggested'].get(name, []) if state['suggest_crops'] else []
    if not accepted and not suggested:
        return {}
    photo = s['photos'][name]
    those = [{'kind': c.kind, 'zoom': c.zoom, 'image': _crop_url(photo, c.kind, c.box),
              'accepted': c.box == accepted} for c in suggested]
    if accepted and not any(c['accepted'] for c in those):
        # From before the rules, the models or the switch were changed.
        those.append({'kind': 'accepted', 'zoom': None, 'accepted': True,
                      'image': _crop_url(photo, 'accepted', accepted)})
    return {'crops': those, 'cropped': bool(accepted), 'whole': _crop_url(photo, 'whole', WHOLE)}


def suggestions(names):
    """For the page: for each kind of suggestion, whether the photos of the TOP N, with these
    `names`, were searched for it, or None if it is off or if nothing was ranked. And what the
    user can do if some were not."""
    search, ranked = state['rank']['search'], ranked_folder()
    crops = ({'complete': search['searched'].issuperset(names)}
             if ranked and state['suggest_crops'] else None)
    light = ({'complete': search['brighter_searched'].issuperset(names)}
             if ranked and state['suggest_brighter'] else None)
    missing = ' and '.join(what for what, known in (('crops', crops), ('brighter versions', light))
                           if known and not known['complete'])
    return {'crop_suggestions': crops, 'brighter_suggestions': light, 'not_searched': missing and (
        f'Photo Curator has not looked for {missing} in all of these photos yet.'
        + ('' if state['finish']['running'] else
           ' Press Start to do it. What is done already is not done again.'))}


def ranked_folder():
    """The folder that the TOP N is from, or None if nothing was ranked."""
    s = state['rank']
    return s['src_folder'] if s['scores'] or s['left_out'] else None


def only_scored():
    """For the page: how many of the photos that can be selected have a score, if Rank ended
    before it got to all of them."""
    s = state['rank']
    if s['running'] or s['complete'] or not s['scores']:
        return None
    return {'scored': len(s['scores']), 'total': s['total']}


def ranking():
    """What Rank and Finish show."""
    with _ranking_lock:
        photos = build_topn()
        return {'folder': ranked_folder(), 'photos': photos, 'coverage': who_appears(),
                'range': state['rank']['range'],
                'removed': len(state['excluded'] | state['taken_out']),
                'taken_out': len(state['taken_out']), 'cull_changed': state['rank']['cull_changed'],
                'only_scored': only_scored(), **suggestions([p['name'] for p in photos])}


def run_rank(folder, ftype='all', pair='both', model=None):
    """With the loaded model of faces.CURRENT, it also finds out what People Coverage needs."""
    s, clock = state['rank'], _Clock()
    with _ending('rank'):
        with open_store() as store:
            analysis = Analysis(store, folder, Settings(type=ftype or 'all', pairs=pair,
                                                        **s['range']))
            if not _narrow(analysis, s):
                return
            with _accepted_lock:
                s.update(photos=analysis.photos, crops=store.crops(folder),
                         brighter=store.brighter(folder), kept=store.kept_as_they_are(folder))
            # Prefer a COMPLETED Dedup on this folder, then a COMPLETED Cull on this
            # folder; otherwise rank the whole folder. Never chain off a partial run,
            # or off a Dedup from before the latest Cull decisions.
            dd = state['dedup']
            culled = _culled_names(analysis)
            if _usable_dedup(folder):
                names, chain = _names_in(analysis, dd['kept_paths']), 'dedup survivors'
                analysis.use_groups(dd['grouping'])
            elif culled is not None:
                names, chain = culled, 'sharp photos'
            else:
                names, chain = list(analysis.photos), 'all photos'
            if _is_complete('dedup', folder) and dd['kept_paths'] and dd['outdated']:
                chain += ' · Cull changed, run Dedup again to leave out duplicates'
            # Honor the Cull file-type filter (RAW / JPG / specific format), and
            # collapse RAW+JPG pairs too (covers ranking straight from Cull/folder).
            before = len(names)
            names, reasons, npairs = decide.without_other_types(names, analysis.settings)
            if analysis.settings.type != 'all':
                of_type = before - sum(r == 'other type' for r in reasons.values())
                chain += f' · {ftype_label(ftype)} only ({of_type} of {before})'
            if npairs:
                chain += f' · {npairs} RAW+JPG pairs → {pair.upper()}'

            skip = set(names)
            if culled is not None:
                skip.update(state['cull']['unread'])
            others = [name for name in analysis.photos if name not in skip]
            scored, in_folder = len(names) + len(others), len(analysis.photos)
            everything = scored + (2 * in_folder if model else 0)
            s['total'] = len(names)

            def watch(done, total, photo):
                if s['cancel']:
                    _say(s, f"Stopped at {done}/{total} · ranked {len(s['scores'])} so far · "
                            f"elapsed {clock.elapsed()}")
                    raise Stopped
                s['progress'] = int((done + 1) / everything * 100)
                _say(s, f"Ranking {photo.name} ({done+1}/{total}, {(done+1)/total*100:.0f}%) · "
                        f"elapsed {clock.elapsed()} · ETA {clock.eta(done, total)}")

            def watch_others(done, total, photo):
                ready = f"ranked {len(s['scores'])} {chain}" if names else 'no images to rank'
                if s['cancel']:
                    _say(s, f"Stopped · {ready} · scored {done} of {total} photos that are left out · "
                            f"elapsed {clock.elapsed()}")
                    raise Stopped
                s['progress'] = int((len(names) + done + 1) / everything * 100)
                final = ('People are not taken into account yet' if model
                         else 'Your TOP photos are final' if names else 'No images to rank')
                _say(s, f"{final} · "
                        f"also scoring the photos that are left out: {photo.name} ({done+1}/{total}) · "
                        f"elapsed {clock.elapsed()} · "
                        f"ETA {clock.eta(len(names) + done, everything)}")

            analysis.rank(names, s['scores'], watch)
            s['complete'] = True
            analysis.rank_others(others, s['left_out'], watch_others)
            unread = _unread(analysis)       # not later: a photo without faces was read

            def watching(text, start):
                def watch_people(done, total, photo):
                    if s['cancel']:
                        _say(s, f"Stopped · ranked {len(s['scores'])} {chain} · "
                                f"People Coverage is not applied · "
                                f"{text} {done} of {total} photos · elapsed {clock.elapsed()}")
                        raise Stopped
                    s['progress'] = min(99, int((start + done + 1) / everything * 100))
                    _say(s, f"People are not taken into account yet · "
                            f"{text} {photo.name} ({done+1}/{total}) · elapsed {clock.elapsed()}"
                            f" · ETA {clock.eta(start + done, everything)}")
                return watch_people

            def look_for_people():
                found, sharpness = {}, {}
                analysis.people(faces.CURRENT, model, found, watching(
                    'looking for faces in', scored))
                analysis.face_sharpness(faces.CURRENT, found, sharpness, watching(
                    'checking how sharp the faces are in', scored + in_folder))
                with_photos = {name: (analysis.photos[name], those)
                               for name, those in found.items()}
                groups = analysis.groups.group_of if analysis.groups else {}
                can_be_selected = list(analysis.photos if culled is None else culled)
                with _ignore_lock:
                    ignored = analysis.ignored_faces(faces.CURRENT)
                    s['people'] = {
                        'found': with_photos, 'sharpness': sharpness, 'ignored': ignored,
                        'groups': {name: c.best for name, c in groups.items()},
                        'left_out': analysis.left_out(can_be_selected, names),
                        # For a mark that is changed later.
                        'left_out_with': lambda marks: decide.left_out(
                            analysis.photos, can_be_selected, marks, analysis.settings, names)}
                    # So that People shows the same.
                    state['people'].update(found=with_photos, ignored=ignored,
                                           src_folder=str(folder), range=s['range'])

            gaps = ''
            if model:
                before = len(analysis.problems)
                look_for_people()
                gaps = _not_searched(len(analysis.problems) - before, 'faces')
            s['progress'] = 100
            if names or (model and s['left_out']):
                _say(s, f"Done · ranked {len(s['scores'])} {chain} · elapsed {clock.elapsed()}"
                        + unread + gaps + _changed(analysis) + ' · Finish comes next')
            else:
                _say(s, ('No images to rank' if analysis.settings.type == 'all'
                         else f'No {ftype_label(ftype)} images to rank') + unread)


def _not_searched(count, what):
    return (f" · couldn't look for {what} in {count} photo{'' if count == 1 else 's'}"
            if count else '')


# --------------------------------------------------------------------------- #
#  FINISH
# --------------------------------------------------------------------------- #
def finish_problem(folder):
    """Why improvements can't be looked for in the photos of this folder now, or None."""
    if ranked_folder() != str(folder):
        return 'Rank this folder first'
    if not (state['suggest_crops'] or state['suggest_brighter']):
        return 'Switch on what Photo Curator should look for'
    return None


class _Kind(NamedTuple):
    """A kind of improvement that Finish looks for."""
    what: str
    needs: Callable          # whether a photo with these faces has to be measured for it
    step: tuple              # the name and version of that measurement
    look_for: Callable       # with the faces, `suggested` and `watch`
    suggested: dict
    searched: set            # the names of the photos that were searched for it


def run_finish(ranking, names, finder, body_model=None, look_for_brighter=False):
    """Look for improvements to suggest in the photos of the TOP N, with these `names`, of a
    `ranking`, state['rank'] as it was when this was started. With the loaded model of
    faces.FINDER: for crops if there is also that of bodies.CURRENT, and for brighter versions.
    Doesn't change which photos are selected."""
    s, search = state['finish'], ranking['search']
    clock, found, light = _Clock(), {}, faces.FINDER
    with _ending('finish'):
        with open_store() as store:
            analysis = Analysis(store, ranking['src_folder'], Settings(),
                                photos={name: ranking['photos'][name] for name in names})
            pace, kinds = _Pace(analysis.at_once), []
            if look_for_brighter:
                kinds.append(_Kind(
                    'brighter versions', analysis.can_be_brighter,
                    (light.lightness_step, light.lightness_version), analysis.brighter,
                    search['brighter'], search['brighter_searched']))
            if body_model:
                kinds.append(_Kind(
                    'crops', analysis.can_be_cropped, (bodies.CURRENT.step, bodies.CURRENT.version),
                    lambda *how: analysis.crops(bodies.CURRENT, body_model, *how),
                    search['suggested'], search['searched']))

            def watching(text, new, look, later):
                """`new` are the names of the photos that this part has to measure, with one
                `look` each. `later(done)` says how many looks the later parts need, as far as
                it is known by then."""
                left = len(new) * look

                def watch(done, total, photo):
                    nonlocal left
                    if s['cancel']:
                        _say(s, f"Stopped · {text} {done} of {total} photos · your TOP photos "
                                f"stay as they are · elapsed {clock.elapsed()}")
                        raise Stopped
                    this = look if photo.name in new else 0
                    pace.next(this)
                    to_do = left + later(done)
                    s['progress'] = max(s['progress'], min(99, int(
                        pace.done / max(pace.done + to_do, 1) * 100)))
                    _say(s, f"{text[0].upper()}{text[1:]} {photo.name} ({done+1}/{total}) · "
                            f"elapsed {clock.elapsed()}{pace.eta(to_do)}")
                    left -= this
                return watch

            counted = needed = known = 0

            def other_parts(done):
                """From the faces found so far. The photos without a result yet may need as many."""
                nonlocal counted, needed, known
                for name in islice(found, counted, None):
                    for kind in kinds:
                        if kind.needs(found[name]):
                            needed += 1
                            known += len(analysis.not_measured([name], kind.step))
                counted = len(found)
                each = needed / done if done else len(kinds)
                return (known + each * (len(names) - done)) * _LATER_LOOK

            analysis.where_faces_are(faces.FINDER, finder, found, watching(
                'looking for faces in', analysis.not_measured(names, *(
                    (entry.step, entry.version) for entry in (faces.CURRENT, faces.FINDER))),
                1, other_parts))
            new = [analysis.not_measured([name for name in found if kind.needs(found[name])],
                                         kind.step) for kind in kinds]
            no_faces, problems, gaps = analysis.problems, {}, ''
            for i, kind in enumerate(kinds):
                # Whatever happens with one kind, the other goes on.
                analysis.problems = dict(no_faces)
                later = sum(map(len, new[i + 1:])) * _LATER_LOOK
                kind.look_for(found, kind.suggested, watching(
                    f'looking for {kind.what} in', new[i], _LATER_LOOK,
                    lambda done, later=later: later))
                for name in analysis.problems:   # an earlier search can have had more luck
                    kind.suggested.pop(name, None)
                kind.searched.update(names)
                problems.update(analysis.problems)
                gaps += _not_searched(sum(reason != CHANGED for reason in
                                          analysis.problems.values()), kind.what)
            s['progress'] = 100
            changed = [name for name, reason in problems.items() if reason == CHANGED]
            count = len(names) - len(problems)
            _say(s, f"Done · looked for {' and '.join(kind.what for kind in kinds)} in {count} "
                    f"photo{'' if count == 1 else 's'} · elapsed {clock.elapsed()}{gaps}"
                    + (f" · changed since Rank, so run it again: {_files(changed)}"
                       if changed else ''))


# --------------------------------------------------------------------------- #
#  PEOPLE
# --------------------------------------------------------------------------- #
# Held while the marks of ignored faces are changed or read again, so that a slower request
# doesn't bring back what a faster one has changed.
_ignore_lock = threading.Lock()


def people_problem():
    """(why People can't be used, whether installing helps), or None."""
    try:
        return None if models.is_installed(faces.CURRENT) else (
            'People recognition is not installed.', True)
    except IncludedError as e:
        return f"People recognition can't be used: {e}.", False
    except ModelError as e:
        return f'People recognition is damaged: {e}.', True


def suggestion_problems(*entries):
    """Why something can't be suggested, for each of the models that is missing or damaged.
    They are all part of the app, so installing doesn't help."""
    problems = []
    for entry in entries:
        try:
            models.is_installed(entry)
        except ModelError as e:
            problems.append(f'{e}.')
    return problems


# --------------------------------------------------------------------------- #
#  INSTALLING WHAT PEOPLE NEEDS
# --------------------------------------------------------------------------- #
_install_lock = threading.Lock()  # two requests at once start one download


def run_install():
    """Download what People needs. What that is and where it comes from is fixed in the
    code. Runs next to any step."""
    s = state['install']

    def watch(done, total):
        if s['cancel']:
            raise Stopped
        s['progress'] = int(done / total * 100)
        if done:                             # or else it is still connecting
            s['status'] = f'{done / 1e6:.1f} of {models.megabytes(total)}'

    try:
        models.install(faces.CURRENT, say=lambda text: None, progress=watch)
        s.update(progress=100, status='Installed')
    except Stopped:
        s['status'] = 'Stopped. Nothing was installed.'
    except ModelError as e:
        s.update(status='Failed', error=f'{e}.')
    except Exception as e:
        logger.error(f"install failed: {e}", exc_info=True)
        s.update(status='Failed', error=f'{e}.')
    finally:
        s['running'] = False


def run_people(folder, entry, model):
    """Find the faces in all photos of the folder that are in the range of dates. Uses nothing
    else from the other steps, and changes nothing for them."""
    s, clock, found = state['people'], _Clock(), {}
    with _ending('people'):
        with open_store() as store:
            analysis = Analysis(store, folder, Settings(**s['range']))
            if not _narrow(analysis, s):
                return

            def summary():
                count = sum(map(len, found.values()))
                return (f"{count} face{'' if count == 1 else 's'} in "
                        f"{sum(map(bool, found.values()))} of {len(found)} photos")

            def show():
                with _ignore_lock:
                    s.update(ignored=analysis.ignored_faces(entry),
                             found={name: (analysis.photos[name], those)
                                    for name, those in found.items()})

            def watch(done, total, photo):
                if s['cancel']:
                    show()
                    _say(s, f"Stopped at {done}/{total} · {summary()}{_unread(analysis)}"
                            f"{_changed(analysis)} · elapsed {clock.elapsed()}")
                    raise Stopped
                s['progress'] = int((done + 1) / total * 100)
                _say(s, f"Looking for faces in {photo.name} ({done+1}/{total}) · {summary()} · "
                        f"elapsed {clock.elapsed()} · ETA {clock.eta(done, total)}")

            analysis.people(entry, model, found, watch)
            show()
            s['progress'] = 100
            _say(s, f"Done in {clock.elapsed()} · {summary()}{_unread(analysis)}"
                    f"{_changed(analysis)}")


def _face_url(photo, number):
    # The time makes it another address once the photo was edited.
    return f'/api/face?path={quote(str(photo.path))}&number={number}&v={photo.mtime}'


def _around(box, width, height):
    """(left, top, side) of a square around a face in a photo of this size."""
    left, top, w, h = box[0] * width, box[1] * height, box[2] * width, box[3] * height
    side = max(1, min(round(1.5 * max(w, h)), width, height))
    return (min(max(0, round(left + w / 2 - side / 2)), width - side),
            min(max(0, round(top + h / 2 - side / 2)), height - side), side)


# The faces of a photo are asked for all at once. Also held while they are deleted.
_face_lock = threading.Lock()


def face_file(path, number, size=160):
    """A thumbnail of a face that People or Rank found in the photo, or None. The first
    request for a photo makes those of all its faces, because decoding is slow."""
    with _face_lock:
        return _face_file(path, number, size)


def _face_file(path, number, size):
    for found in (state['people']['found'], (state['rank']['people'] or {}).get('found', {})):
        photo, those = found.get(Path(path).name, (None, []))
        if 0 <= number < len(those) and str(photo.path) == path:
            break
    else:
        return None
    key = hashlib.md5(f'{path}:{photo.mtime}:{faces.CURRENT.step}:'
                      f'{faces.CURRENT.version}'.encode()).hexdigest()
    out = paths.face_folder() / f'{key}_{number}.jpg'
    if out.exists():
        return out
    try:
        if not photo.is_unchanged():           # the faces are somewhere else by now
            return None
        # Decoded like for the model, so that the boxes fit whatever the format.
        bgr = images.imread_bgr(path, reduced=False)
        if bgr is None:
            return None
        # Not with its parents: a cache folder that is gone was removed when the app ended, or by
        # the system, and a new one would not be private.
        paths.face_folder().mkdir(mode=0o700, exist_ok=True)
        for n, face in enumerate(those):
            left, top, side = _around(face.box, bgr.shape[1], bgr.shape[0])
            square = Image.fromarray(bgr[top:top + side, left:left + side, ::-1])
            square.thumbnail((size, size), Image.Resampling.LANCZOS)
            square.save(paths.face_folder() / f'{key}_{n}.jpg', format='JPEG', quality=85)
        return out
    except OSError as e:
        logger.warning(f"face thumb fail {path}: {e}")
        return None


# --------------------------------------------------------------------------- #
#  CROPS AND BRIGHTER VERSIONS
# --------------------------------------------------------------------------- #
# Held while what the user accepted is changed or read again.
_accepted_lock = threading.Lock()


WHOLE = (0.0, 0.0, 1.0, 1.0)


def _used_box(name):
    return state['rank']['crops'].get(name, WHOLE)


def _version(photo, box, how):
    # Another address for another picture, because browsers keep it.
    return hashlib.md5(f'{photo.mtime}:{box}:{how}'.encode()).hexdigest()[:12]


def _crop_url(photo, kind, box):
    """A part of a photo, brighter if the user accepted that: the page never shows a part in
    a way in which it won't be exported."""
    return (f'/api/crop?path={quote(str(photo.path))}&kind={kind}'
            f"&v={_version(photo, box, state['rank']['brighter'].get(photo.name))}")


def _brighter_url(photo, kind, how):
    """The photo with this Brighter, or as it is, and only the part that the user accepted."""
    return (f'/api/brighter?path={quote(str(photo.path))}&kind={kind}'
            f'&v={_version(photo, _used_box(photo.name), how)}')


def _brighter_versions(how):
    """{kind: its Brighter} that the user can choose from, if `how` is suggested."""
    return {'little': a_little(how), 'full': how} if how else {}


def _suggested_brighter(name):
    return _brighter_versions(state['rank']['search']['brighter'].get(name))


def _send_picture(photo, box, how, size=1600):
    """A picture for the page. The browser may only keep it if it is the one that belongs to
    this address: what is accepted can have changed since the page got it."""
    f = crop_file(photo, box, how, size) if box else None
    if not f:
        abort(404)
    resp = send_file(str(f))
    current = request.args.get('v') == _version(photo, box, how)
    resp.headers['Cache-Control'] = 'public, max-age=86400' if current else 'no-store'
    return resp


def _ranked_photo(path):
    """The Photo at this path in the ranked folder, or None."""
    photo = state['rank']['photos'].get(Path(path).name) if isinstance(path, str) else None
    return photo if photo and str(photo.path) == path and _safe_image_path(path) else None


def _suggested_box(photo, kind):
    return next((c.box for c in state['rank']['search']['suggested'].get(photo.name, [])
                 if c.kind == kind), None)


def crop_file(photo, box, how=None, size=1600):
    """A small JPEG of a part of a photo, brighter if there is a Brighter, or None."""
    key = hashlib.md5(f'{photo.path}:{photo.mtime}:{box}:{size}:crop-v2'
                      f'{how or ""}'.encode()).hexdigest()
    out = paths.cache_folder() / f'{key}_crop.jpg'
    try:
        if not photo.is_unchanged():
            return None
        if not out.exists():
            _write_whole(out, lambda part: write_preview(photo.path, part, box, size, how))
        return out
    except Exception as e:           # each image library raises its own kinds
        logger.warning(f"crop preview fail {photo.path}: {e}")
        return None


# --------------------------------------------------------------------------- #
#  HTML
# --------------------------------------------------------------------------- #
HTML = r'''<!doctype html><html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Photo Curator v8.0</title>
<style>
  :root{--bg:#f4f6fb;--panel:#fff;--panel2:#eef1f7;--text:#1c2330;--muted:#6b7280;
        --accent:#2563eb;--good:#16a34a;--warn:#d97706;--bad:#dc2626;--border:#dde3ec;--shadow:rgba(20,40,80,.10);color-scheme:light}
  [data-theme=dark]{--bg:#0f141c;--panel:#161d28;--panel2:#1d2633;--text:#e8edf5;--muted:#9aa6b6;
        --accent:#3b82f6;--border:#27313f;--shadow:rgba(0,0,0,.5);color-scheme:dark}
  *{box-sizing:border-box}
  body{margin:0;height:100vh;display:flex;flex-direction:column;font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;background:var(--bg);color:var(--text)}
  .top{display:flex;align-items:center;justify-content:space-between;padding:12px 20px;background:linear-gradient(90deg,#1e40af,#2563eb);color:#fff}
  .brand{font-size:17px;font-weight:700}.brand small{font-weight:400;opacity:.8;font-size:12px}
  .steps{display:flex;gap:8px}
  .step{font-family:inherit;line-height:1.5;padding:7px 16px;background:rgba(255,255,255,.18);border:2px solid transparent;border-radius:9px;cursor:pointer;font-weight:600;font-size:13px;color:#fff}
  .step:hover{background:rgba(255,255,255,.3)} .step.active{background:#fff;color:var(--accent)}
  .step:focus-visible{outline:3px solid #fbbf24;outline-offset:2px}
  .theme{background:rgba(255,255,255,.18);border:none;color:#fff;width:38px;height:32px;border-radius:8px;cursor:pointer}
  .viewport{display:flex;flex:1;min-height:0}
  .sidebar{width:300px;flex:0 0 300px;background:var(--panel);border-right:1px solid var(--border);padding:16px;overflow:hidden;display:flex;flex-direction:column}
  /* Scrollable region holds folder + settings + stats; the action footer below
     is pinned so Start / Export stay above the fold. */
  .sidebar-scroll{flex:1;min-height:0;overflow-y:auto;display:flex;flex-direction:column;gap:12px;padding-right:4px}
  .sidebar-actions{flex:0 0 auto;display:flex;flex-direction:column;gap:8px;padding-top:10px;margin-top:6px;border-top:1px solid var(--border)}
  #shortcuts{display:flex;flex-direction:column}
  .folder-row{display:flex;gap:8px;align-items:stretch}
  .folder-row input{flex:1;min-width:0}
  .folder-row .btn{width:auto;flex:0 0 auto;white-space:nowrap;padding:11px 16px}
  .main{flex:1;overflow-y:auto;padding:14px 18px}
  .sidebar-title{font-size:11px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--muted)}
  input[type=text],input[type=number],input[type=datetime-local]{width:100%;padding:8px 10px;border:1px solid var(--border);border-radius:8px;background:var(--panel2);color:var(--text);-webkit-text-fill-color:var(--text)}
  input[type=text]::placeholder,input[type=number]::placeholder{color:var(--muted);-webkit-text-fill-color:var(--muted)}
  .btn{width:100%;padding:11px;border:none;border-radius:9px;background:var(--accent);color:#fff;font-weight:600;cursor:pointer;font-size:14px}
  .btn:hover{filter:brightness(1.07)}
  .btn.stopping{background:var(--bad)}
  .btn.plain{background:var(--panel2);color:var(--text);border:1px solid var(--border)}
  .notice p{margin:0 0 8px}
  .btn-ghost{width:100%;padding:9px;border:1px solid var(--border);border-radius:9px;background:var(--panel);color:var(--text);cursor:pointer;font-weight:500}
  .btn.god{background:linear-gradient(90deg,#f59e0b,#d946ef);font-weight:700}
  .btn.god.stopping{background:var(--bad)}
  .shortcut{display:flex;align-items:center;gap:8px;padding:8px 10px;border:1px solid var(--border);border-radius:8px;background:var(--panel);cursor:pointer;font-size:13px;margin-top:4px;width:100%;text-align:left}
  .shortcut:hover{border-color:var(--accent)}
  .tag{font-size:9px;font-weight:700;padding:2px 5px;border-radius:4px;color:#fff}
  .tag.sd{background:var(--good)} .tag.recent{background:var(--warn)}
  .wgroup{margin-bottom:6px}
  .wgroup label{display:flex;justify-content:space-between;font-size:12px;font-weight:600;margin-bottom:3px}
  .wgroup label b{color:var(--accent)} .wgroup input[type=range]{width:100%}
  .slider-value{font-size:11px;color:var(--muted)}
  /* the dates in Cull: a bar for each session, and two sliders side by side in one place. At the
     same session, their handles are next to each other, so that both can always be moved */
  .dates{--thumb:14px;margin-bottom:14px}
  .dates .bars{position:relative;height:30px;border-bottom:1px solid var(--border)}
  .dates .bars i{position:absolute;bottom:0;left:calc(var(--thumb) + var(--at)*(100% - 2*var(--thumb)));transform:translateX(-50%);width:min(18px,calc((100% - 2*var(--thumb))/var(--of)*.8));min-width:2px;border-radius:3px 3px 0 0;background:var(--muted);opacity:.35}
  .dates .bars i.in{background:var(--accent);opacity:1}
  .dates .handles{position:relative;height:22px;margin-bottom:6px}
  .dates .handles::before{content:'';position:absolute;left:0;right:0;top:9px;height:4px;border-radius:2px;background:var(--border)}
  .dates .handles input{position:absolute;top:0;width:calc(100% - var(--thumb));height:22px;margin:0;padding:0;background:none;-webkit-appearance:none;appearance:none;pointer-events:none}
  .dates .handles #dateFrom{left:0}.dates .handles #dateTo{right:0}
  .dates .handles input::-webkit-slider-runnable-track{height:22px;background:none}
  .dates .handles input::-moz-range-track{height:22px;background:none}
  .dates .handles input::-webkit-slider-thumb{-webkit-appearance:none;width:var(--thumb);height:22px;border:2px solid var(--panel);border-radius:8px 3px 3px 8px;background:var(--accent);cursor:ew-resize;pointer-events:auto}
  .dates .handles input::-moz-range-thumb{box-sizing:border-box;width:var(--thumb);height:22px;border:2px solid var(--panel);border-radius:8px 3px 3px 8px;background:var(--accent);cursor:ew-resize;pointer-events:auto}
  .dates .handles #dateTo::-webkit-slider-thumb{border-radius:3px 8px 8px 3px}
  .dates .handles #dateTo::-moz-range-thumb{border-radius:3px 8px 8px 3px}
  .dates .handles input:focus{outline:none}
  .dates .handles input:focus-visible::-webkit-slider-thumb{outline:3px solid #fbbf24;outline-offset:1px}
  .dates .handles input:focus-visible::-moz-range-thumb{outline:3px solid #fbbf24;outline-offset:1px}
  .dates .times{display:grid;grid-template-columns:auto 1fr;gap:5px 8px;align-items:center}
  .dates .times label{margin:0}
  .dates .times input{min-width:0;padding:5px 8px;font:inherit;font-size:12px}
  .dates #dateCount{margin-top:5px}
  #datesUsed{margin-bottom:12px;font-size:12px}#datesUsed:empty{display:none}
  .notice{margin-top:6px;padding:7px 9px;border-left:3px solid var(--warn);border-radius:4px;background:var(--panel);font-size:12px}
  .notice:empty{display:none}
  .main>.notice{margin:0 0 14px;font-size:13px}
  #exportResult{font-size:12px;overflow-wrap:anywhere}
  #exportResult ul{margin:4px 0 0;padding-left:16px;max-height:160px;overflow-y:auto}
  .check{display:flex;align-items:center;gap:7px;font-size:12px;cursor:pointer;padding:8px;background:var(--panel2);border-radius:8px}
  .stat-row{display:flex;justify-content:space-between;font-size:13px;padding:3px 0}.stat-row .v{font-weight:700;color:var(--accent)}
  .panel-box{background:var(--panel2);border-radius:10px;padding:12px}
  .progress-wrap{margin-bottom:12px;display:none}
  .progress-bar{height:6px;background:var(--panel2);border-radius:3px;overflow:hidden}
  .progress-fill{height:100%;width:0;background:var(--accent);transition:width .25s}
  .progress-text{font-size:12px;color:var(--muted);margin-top:5px}
  .gallery{display:grid;grid-template-columns:repeat(auto-fill,minmax(165px,1fr));gap:12px}
  .empty{grid-column:1/-1;text-align:center;color:var(--muted);padding:60px 0}.empty .icon{font-size:44px}
  .empty .title{font-size:19px;font-weight:700;color:var(--text);margin:12px 0 4px}
  .empty p{margin:0 0 16px;font-size:14px}
  .empty .lines{display:inline-flex;flex-direction:column;gap:9px;text-align:left;font-size:14px;line-height:1.4}
  .empty .lines b{color:var(--accent)}
  .photo-card{position:relative;border-radius:9px;overflow:hidden;background:var(--panel2);border:2px solid transparent;cursor:pointer}
  .photo-card:hover{border-color:var(--accent);box-shadow:0 4px 12px var(--shadow)}
  .photo-card.kept{border-color:var(--good)} .photo-card.rejected{opacity:.5}
  .photo-card.soft{border-color:var(--warn)}
  .badge.soft{background:var(--warn)}
  .filter-bar{display:flex;gap:8px;margin-bottom:12px;flex-wrap:wrap}
  .pager{display:flex;align-items:center;gap:14px;justify-content:center;margin:4px 0 14px;font-size:13px}
  .pager button{padding:6px 14px;border:1px solid var(--border);border-radius:6px;background:var(--panel);
                cursor:pointer;font-weight:600}
  .pager button:disabled{opacity:.4;cursor:not-allowed}
  .chip{padding:5px 12px;border:1px solid var(--border);border-radius:16px;background:var(--panel);color:var(--text);cursor:pointer;font-size:12px;font-weight:600}
  .chip:hover{border-color:var(--accent)} .chip.active{background:var(--accent);color:#fff;border-color:var(--accent)}
  .chip-sep{width:1px;height:18px;background:var(--border);margin:0 4px;align-self:center}
  .ftype{flex:none;margin-left:4px;padding:1px 5px;border-radius:3px;background:#8a2be2;color:#fff;font-size:9px;font-weight:700;letter-spacing:.5px}
  .ftype.jpg{background:#64748b}
  .ftype.heic{background:#0d9488}
  .wgroup select{width:100%;padding:7px 9px;border:1px solid var(--border);border-radius:8px;background:var(--panel);color:var(--text);font-size:13px}
  .badge-tier{border:none;cursor:pointer;font:inherit;font-size:10px;font-weight:700}
  .badge-tier:hover{filter:brightness(1.15);box-shadow:0 0 0 2px rgba(0,0,0,.25)}
  .rank-num{position:absolute;top:6px;left:6px;background:var(--accent);color:#fff;min-width:24px;height:24px;padding:0 6px;border-radius:12px;display:flex;align-items:center;justify-content:center;font-size:12px;font-weight:700;z-index:5}
  .badge{position:absolute;top:6px;right:6px;color:#fff;padding:2px 7px;border-radius:4px;font-size:10px;font-weight:700;z-index:5}
  .badge.good{background:var(--good)} .badge.bad{background:var(--bad)}
  .badge.cover{background:#7c3aed}
  .marks{position:absolute;left:6px;right:6px;bottom:6px;display:flex;flex-wrap:wrap;gap:4px;z-index:5}
  .marks .badge{position:static;background:#0f766e}.marks .badge.light{background:#a8480b}
  .marks .badge[hidden]{display:none}
  .thumb{position:relative}
  .status-toggle{position:absolute;bottom:34px;right:6px;z-index:6;border:none;border-radius:5px;padding:4px 8px;font-size:10px;font-weight:700;cursor:pointer;background:rgba(0,0,0,.62);color:#fff}
  .status-toggle:hover{background:rgba(0,0,0,.85)}
  .photo-img{width:100%;aspect-ratio:3/2;object-fit:cover;display:block}
  .photo-info{padding:6px 8px}.pi-row{display:flex;align-items:center;gap:6px}
  .photo-name{flex:1;font-size:11px;color:var(--muted);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .photo-score{font-size:15px;font-weight:700;color:var(--accent)}
  /* people */
  .people{grid-column:1/-1;min-width:0}
  .people h2{font-size:15px;margin:22px 0 2px}.people h2:first-child{margin-top:4px}
  .people h2 span{color:var(--accent);margin-left:4px}
  .people p{margin:0 0 10px;font-size:12px;color:var(--muted)}
  .person{display:flex;align-items:flex-start;gap:12px;padding:8px 0;border-top:1px solid var(--border)}
  .person-label{flex:0 0 clamp(84px,14vw,122px);font-size:13px;font-weight:600}
  .person-label span{display:block;font-size:12px;font-weight:400;color:var(--muted)}
  .show-all,.ignore{display:block;margin-top:2px;padding:2px 0;border:none;background:none;color:var(--accent);font:inherit;font-size:12px;font-weight:600;text-align:left;cursor:pointer}
  .show-all{display:none}
  .show-all:hover,.show-all:focus-visible,.ignore:hover,.ignore:focus-visible{text-decoration:underline}
  .person.long .show-all,.person.open .show-all{display:block}
  .person-label .note{min-height:18px}
  .single .ignore{width:84px;font-size:11px;text-align:center}
  .ignored .face img,.face.ignored img{opacity:.35}
  .faces{display:flex;gap:8px;min-width:0;padding:3px}
  .person .faces{flex:1;overflow-x:auto}
  .person.open .faces{flex-wrap:wrap}
  .people>.faces{flex-wrap:wrap}
  .face{flex:0 0 auto;width:84px;padding:0;border:none;background:none;color:var(--muted);font:inherit;font-size:11px;cursor:pointer}
  .face img{display:block;width:84px;height:84px;object-fit:cover;border-radius:9px;background:var(--panel2)}
  .face:hover img,.face:focus-visible img{box-shadow:0 0 0 3px var(--accent)}
  .face:focus{outline:none}
  /* installing what People needs: in the People view, and in the sidebar in Rank */
  .install{text-align:left;font-size:13px;line-height:1.5;color:var(--text);overflow-wrap:anywhere}
  .empty .install{display:inline-block;width:100%;max-width:520px}
  .install p{margin:0 0 8px;font-size:inherit}
  .install .btn{width:auto;padding:9px 20px}
  .install .btn:focus-visible{outline:3px solid #fbbf24;outline-offset:2px}
  .install p:focus{outline:none}
  .install .progress-bar{margin:4px 0 5px;background:var(--border)}
  .install ul{margin:0 0 10px;padding-left:18px}
  .install code{display:block;margin:3px 0 8px;padding:6px 9px;border:1px solid var(--border);border-radius:6px;background:var(--panel2);font-size:12px;overflow-wrap:anywhere;user-select:all}
  .notice .install{font-size:12px}
  /* who appears in the TOP N */
  .appear{margin-bottom:14px;font-size:13px}
  .appear p{margin:0 0 8px}.appear .muted{color:var(--muted)}
  .crop-line{display:flex;flex-wrap:wrap;align-items:center;gap:4px 12px;margin-bottom:14px;font-size:13px}
  .crop-line[hidden]{display:none}
  .appear .faces{flex-wrap:wrap;align-items:flex-start;max-height:280px;overflow-y:auto;margin-bottom:8px}   /* there can be many */
  .remove-btn{flex:0 0 auto;border:none;background:rgba(220,38,38,.12);color:#dc2626;border-radius:5px;font-size:10px;font-weight:700;padding:2px 7px;cursor:pointer;line-height:1.5}
  .remove-btn:hover{background:#dc2626;color:#fff}
  #removedBox{font-size:12px;color:var(--muted);margin-top:2px}#removedBox a{color:var(--accent);cursor:pointer;text-decoration:underline}
  /* lightbox */
  .lightbox{position:fixed;inset:0;background:rgba(0,0,0,.92);z-index:200;display:none;flex-direction:column;align-items:center;justify-content:center}
  .lightbox.open{display:flex}
  .lb-whole{display:contents;color:#fff;font-size:12px}
  .lb-whole.loading>*{display:none}
  .lb-whole.loading::after{content:'Loading…';opacity:0;animation:lb-late 0s .25s forwards}   /* not for a moment only */
  @keyframes lb-late{to{opacity:.75}}
  .lb-img{max-width:62vw;max-height:80vh;object-fit:contain;border-radius:6px}
  .lb-bar{position:absolute;top:0;left:0;right:320px;display:flex;justify-content:space-between;align-items:center;padding:14px 22px;color:#fff;z-index:20;background:linear-gradient(180deg,rgba(0,0,0,.6),transparent)}
  .lb-close{background:rgba(255,255,255,.2);border:none;color:#fff;font-size:22px;width:42px;height:42px;border-radius:50%;cursor:pointer;z-index:30}
  .lb-close:hover{background:rgba(255,255,255,.4)}
  .lb-actions{display:flex;gap:10px;align-items:center;z-index:30}
  .lb-btn{border:none;border-radius:9px;height:38px;padding:0 14px;font-size:13px;line-height:1;font-weight:700;cursor:pointer;color:#fff;display:inline-flex;align-items:center;justify-content:center;box-sizing:border-box}
  .lb-btn.remove{background:rgba(220,38,38,.85)} .lb-btn.remove:hover{background:#dc2626}
  .lb-btn.restore{background:rgba(255,255,255,.22)} .lb-btn.restore:hover{background:rgba(255,255,255,.4)}
  .lb-btn.toggle{background:rgba(37,99,235,.85)} .lb-btn.toggle:hover{background:#2563eb}
  /* the photo next to its crops */
  .lb-compare{position:absolute;inset:76px 400px 24px 84px;display:flex;gap:18px;align-items:center;justify-content:center;color:#fff}
  .lb-compare[hidden],.lb-parts[hidden]{display:none}
  .lb-parts{position:absolute;top:72px;left:84px;right:400px;display:flex;justify-content:center;gap:6px;z-index:20}
  .lb-parts button{border:1px solid rgba(255,255,255,.35);border-radius:16px;padding:6px 14px;background:rgba(255,255,255,.1);color:#fff;font:inherit;font-size:12px;font-weight:600;cursor:pointer}
  .lb-parts button:hover{background:rgba(255,255,255,.3)}
  .lb-parts button[aria-pressed=true]{background:#fff;color:#111827}
  .lb-parts button:focus-visible{outline:3px solid #93c5fd;outline-offset:2px}
  .lb-parts:not([hidden])+.lb-compare{top:116px}
  .lb-choice{flex:1 1 0;min-width:0;margin:0;display:flex;flex-direction:column;align-items:center;gap:8px;font-size:12px;text-align:center}
  .lb-choice img{max-width:100%;max-height:calc(100vh - 230px);border-radius:6px;outline:3px solid transparent;outline-offset:3px}
  .lb-choice.used img{outline-color:#4ade80}
  .lb-choice .used-text{min-height:18px;font-weight:700;color:#4ade80}
  .lb-choice .closer{min-height:18px;opacity:.75}
  .lb-choice button{border:1px solid rgba(255,255,255,.35);border-radius:9px;padding:9px 14px;background:rgba(255,255,255,.14);color:#fff;font:inherit;font-size:13px;font-weight:700;cursor:pointer}
  .lb-choice button:hover{background:rgba(255,255,255,.3)}
  .lb-choice.used button{background:#15803d;border-color:#15803d}
  .lb-choice button:focus-visible{outline:3px solid #93c5fd;outline-offset:2px}
  .lb-nav{position:absolute;top:50%;transform:translateY(-50%);background:rgba(255,255,255,.15);border:none;color:#fff;font-size:30px;width:54px;height:54px;border-radius:50%;cursor:pointer;z-index:20}
  .lb-prev{left:18px}.lb-next{right:338px}
  .lb-side{position:absolute;right:0;top:0;bottom:0;width:300px;background:rgba(15,20,28,.95);color:#fff;padding:22px 20px 28px;overflow-y:auto;z-index:10}
  .lb-side h3{margin:16px 0 6px;font-size:11px;font-weight:700;letter-spacing:.05em;text-transform:uppercase;opacity:.65;display:flex;justify-content:space-between;align-items:baseline}
  .lb-side h3 span{font-size:12px;opacity:.9;color:#93c5fd}
  .bar{display:flex;align-items:center;gap:8px;margin:6px 0;font-size:11px;cursor:help}
  .bar .lab{flex:0 0 104px;opacity:.85}
  .bar .track{flex:1;display:block;height:8px;background:rgba(255,255,255,.14);border-radius:4px;overflow:hidden}
  .bar .fill{display:block;height:100%;border-radius:4px;transition:width .25s}
  .bar .num{flex:0 0 26px;text-align:right;font-weight:700}.bar.cat .lab{font-weight:700;opacity:1}
  .exrow{display:grid;grid-template-columns:74px 1fr;gap:10px;align-items:baseline;margin:7px 0;font-size:12px}
  .exrow .lab{opacity:.55;font-size:11px}
  .exrow .val{text-align:right;line-height:1.35;overflow-wrap:break-word}
  .lb-parts:not([hidden])+.lb-compare .lb-choice img{max-height:calc(100vh - 270px)}
  /* the brightness: one large picture, and its versions below */
  .lb-light{position:absolute;inset:76px 84px 18px;display:flex;flex-direction:column;align-items:center;gap:8px;overflow-y:auto;color:#fff;font-size:12px;text-align:center}
  .lb-light[hidden]{display:none}
  .lb-parts:not([hidden])~.lb-light{top:116px}
  .lb-stage{position:relative;flex:1 1 0;min-height:160px;width:100%;border-radius:6px;cursor:pointer;touch-action:pinch-zoom;user-select:none;-webkit-user-select:none;-webkit-touch-callout:none}
  .lb-stage>*{position:absolute;inset:0;width:100%;height:100%;display:grid;place-items:center;object-fit:contain;visibility:hidden;pointer-events:none}
  .lb-stage>.on{visibility:visible}
  .lb-stage.loading>*{visibility:hidden}
  .lb-stage.loading::after{content:'Loading…';position:absolute;inset:0;display:grid;place-items:center;opacity:.75}
  .lb-shown{min-height:17px;font-size:13px;font-weight:700}
  .lb-versions{display:flex;gap:10px;justify-content:center}
  .lb-versions button{width:112px;border:2px solid transparent;border-radius:9px;padding:5px;background:rgba(255,255,255,.1);color:#fff;font:inherit;font-weight:600;cursor:pointer;display:flex;flex-direction:column;align-items:center;gap:4px}
  .lb-versions button:hover{background:rgba(255,255,255,.25)}
  .lb-versions button[aria-pressed=true]{border-color:#fff}
  .lb-versions img{width:100%;height:56px;object-fit:contain}
  .lb-versions .used-text{min-height:15px;font-weight:700;color:#4ade80}
  .lb-decide{display:flex;gap:10px;justify-content:center;flex-wrap:wrap}
  .lb-decide button{border:1px solid rgba(255,255,255,.35);border-radius:9px;padding:9px 14px;background:rgba(255,255,255,.14);color:#fff;font:inherit;font-size:13px;font-weight:700;cursor:pointer}
  .lb-decide button:hover{background:rgba(255,255,255,.3)}
  .lb-decide button.done{background:#15803d;border-color:#15803d}
  .lb-stage:focus-visible,.lb-versions button:focus-visible,.lb-decide button:focus-visible{outline:3px solid #93c5fd;outline-offset:2px}
  .lb-hold{min-height:15px;opacity:.75}
  .one .lb-side{display:none!important}
  .one .lb-bar{right:0}
  .one .lb-parts{right:84px}.one .lb-next{right:18px}
  @media(max-width:1300px){   /* no room for the scores next to the photos */
    .comparing .lb-side{display:none!important}
    .comparing .lb-bar{right:0}
    .comparing .lb-compare,.comparing .lb-parts{right:84px}.comparing .lb-next{right:18px}
  }
  @media(max-width:1000px){
    .lb-compare{flex-direction:column;justify-content:flex-start;overflow-y:auto;padding:0 8px}
    .lb-choice{flex:0 0 auto;width:100%}
    .lb-choice img,.lb-parts:not([hidden])+.lb-compare .lb-choice img{max-height:52vh}
  }
  @media(max-width:860px){    /* the steps get a line of their own */
    .top{flex-wrap:wrap;gap:8px;padding:10px 12px}
    .steps{order:1;width:100%;gap:5px}
    .step{flex:1 1 auto;padding:7px 4px;white-space:nowrap}
  }
  @media(max-width:760px){
    .comparing .lb-compare{inset:76px 62px 16px 62px}
    .comparing .lb-parts{left:62px;right:62px}
    .comparing .lb-light{left:62px;right:62px}
    .comparing .lb-parts:not([hidden])+.lb-compare{top:116px}
    .lb-versions{gap:6px}.lb-versions button{width:auto;flex:1 1 0;min-width:0;max-width:112px}
    .comparing .lb-nav{width:42px;height:42px;font-size:24px}
    .comparing .lb-prev{left:10px}.comparing .lb-next{right:10px}
  }
  .top-right{display:flex;align-items:center;gap:10px}
  /* toasts */
  .toast-wrap{position:fixed;bottom:22px;left:50%;transform:translateX(-50%);z-index:400;display:flex;flex-direction:column;gap:8px;align-items:center;pointer-events:none}
  .toast{background:var(--panel);color:var(--text);border:1px solid var(--border);border-left:4px solid var(--accent);
         box-shadow:0 10px 34px var(--shadow);border-radius:10px;padding:12px 18px;font-size:13px;max-width:460px;
         opacity:0;transform:translateY(12px);transition:opacity .25s,transform .25s;white-space:pre-line;text-align:center}
  .toast.show{opacity:1;transform:translateY(0)}
  .toast.good{border-left-color:var(--good)} .toast.bad{border-left-color:var(--bad)} .toast.info{border-left-color:var(--accent)}
</style></head><body>
<div class="top">
  <div class="brand">🎞️ Photo Curator <small>v8.0</small></div>
  <div class="steps">
    <button class="step active" data-step="cull" aria-current="step">1 · Cull</button>
    <button class="step" data-step="dedup">2 · Dedup</button>
    <button class="step" data-step="rank">3 · Rank</button>
    <button class="step" data-step="finish">4 · Finish</button>
    <button class="step" data-step="people">People</button>
  </div>
  <div class="top-right">
    <button class="theme" id="themeToggle">🌙</button>
  </div>
</div>
<div class="viewport">
  <div class="sidebar">
    <div class="sidebar-scroll">
      <div class="sidebar-title">📁 Folder</div>
      <div class="folder-row">
        <input type="text" id="folderInput" placeholder="/path/to/photos">
        <button class="btn" id="browseBtn">Browse…</button>
      </div>
      <div id="shortcuts"></div>

      <div class="sidebar-title" style="margin-top:6px" id="settingsTitle">⚙️ Settings</div>
      <div id="settingsPanel"></div>

      <div id="exportPanel" style="display:none">
        <div class="sidebar-title" style="margin-bottom:4px">⬇ Export</div>
        <div class="panel-box">
          <div class="wgroup"><label for="exportProfile">Profile</label>
            <select id="exportProfile"></select>
            <div class="slider-value" id="exportDescription"></div>
            <div class="notice" id="exportWarning"></div>
            <div class="notice" id="exportCrops" role="status"></div>
            <div class="notice" id="exportLight" role="status"></div></div>
          <div class="wgroup"><label for="exportOutput">Output folder</label>
            <div class="folder-row">
              <input type="text" id="exportOutput" placeholder="Downloads" aria-describedby="exportWhere">
              <button class="btn" id="exportBrowse">Browse…</button></div>
            <div class="slider-value" id="exportWhere" style="overflow-wrap:anywhere"></div></div>
          <div id="exportResult"></div>
        </div>
      </div>

      <div class="panel-box">
        <div class="stat-row" data-steps="cull dedup rank people"><span>Images</span><span class="v" id="sImages">0</span></div>
        <div class="stat-row" data-steps="cull"><span>Sharp</span><span class="v" id="sSharp">0</span></div>
        <div class="stat-row" data-steps="cull"><span>Soft (recoverable)</span><span class="v" id="sSoft" style="color:var(--warn)">0</span></div>
        <div class="stat-row" data-steps="cull"><span>Blurry</span><span class="v" id="sBlurry">0</span></div>
        <div class="stat-row" data-steps="dedup"><span>Unique (dedup)</span><span class="v" id="sGroups">0</span></div>
        <div class="stat-row" data-steps="people"><span>Faces</span><span class="v" id="sFaces">0</span></div>
        <div class="stat-row" data-steps="people"><span>People</span><span class="v" id="sPeople">0</span></div>
        <div class="stat-row" data-steps="cull dedup rank finish"><span>Showing</span><span class="v" id="sShowing">0</span></div>
        <div id="removedBox" style="display:none">Removed <b id="removedN">0</b><span id="takenOut"></span> · <a id="restoreAll">restore all</a></div>
      </div>
    </div>

    <!-- Pinned action footer: always visible regardless of scroll / window height -->
    <div class="sidebar-actions">
      <div id="exportProgress" style="display:none">
        <div class="progress-bar"><div class="progress-fill" id="exportFill"></div></div>
        <div class="progress-text" id="exportStatus"></div></div>
      <button class="btn" id="exportBtn" style="display:none"></button>
      <button class="btn" id="startBtn">🚀 Start</button>
      <button class="btn god" id="godBtn" title="Run Cull → Dedup → Rank automatically, and go on to Finish">⚡ God Mode · Run All</button>
    </div>
  </div>
  <div class="main">
    <div class="progress-wrap" id="progressWrap">
      <div class="progress-bar"><div class="progress-fill" id="progressFill"></div></div>
      <div class="progress-text" id="progressText">…</div>
    </div>
    <div class="filter-bar" id="filterBar" role="group" aria-label="Which photos to show" style="display:none"></div>
    <div class="pager" id="pager" style="display:none"></div>
    <div class="notice" id="datesChanged" role="status"></div>
    <div class="notice" id="cullChanged" role="status"></div>
    <div class="appear" id="appear" role="status" style="display:none"></div>
    <div class="crop-line" id="cropLine" hidden><span id="cropText" role="status"></span><span id="lightText" role="status"></span><span id="notSearched" role="status"></span>
      <button class="chip" id="cropReview">Review</button></div>
    <div class="gallery" id="gallery"><div class="empty"><div class="icon">🎞️</div><div>Pick a folder, then Start</div></div></div>
  </div>
</div>

<div class="lightbox" id="lightbox">
  <div class="lb-bar">
    <div><div id="lbName">—</div><div style="font-size:12px;opacity:.7" id="lbCount"></div></div>
    <div class="lb-actions">
      <button class="lb-btn toggle" id="lbToggle" style="display:none">→ Blurry</button>
      <button class="lb-btn restore" id="lbRestore" style="display:none">↺ Restore all</button>
      <button class="lb-btn remove" id="lbRemove" style="display:none">✕ Remove</button>
      <button class="lb-close" id="lbClose">✕</button>
    </div>
  </div>
  <button class="lb-nav lb-prev" id="lbPrev">‹</button>
  <div class="lb-whole" id="lbWhole"></div>
  <div class="lb-parts" id="lbParts" role="group" aria-label="What to compare" hidden><button data-part="crop">Crop</button><button data-part="light">Brightness</button></div>
  <div class="lb-compare" id="lbCompare" role="group" aria-label="The whole photo and its crops" hidden></div>
  <div class="lb-light" id="lbLight" role="group" aria-label="The photo and its brighter versions" hidden>
    <div class="lb-stage" id="lbStage" tabindex="0" role="img"></div>
    <div class="lb-shown" id="lbShown" role="status"></div>
    <div class="lb-versions" id="lbVersions" role="group" aria-label="Which version to show"></div>
    <div class="lb-decide"><button id="lbUse"></button><button id="lbKeep"></button></div>
    <div class="lb-hold" id="lbHold"></div>
  </div>
  <button class="lb-nav lb-next" id="lbNext">›</button>
  <div class="lb-side" id="lbSide"></div>
</div>

<div class="toast-wrap" id="toastWrap"></div>

<script>
function toast(msg,type){
  const w=document.getElementById('toastWrap');
  const el=document.createElement('div');el.className='toast '+(type||'good');el.textContent=msg;
  w.appendChild(el);requestAnimationFrame(()=>el.classList.add('show'));
  setTimeout(()=>{el.classList.remove('show');setTimeout(()=>el.remove(),300);},3600);
}
const esc=s=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
let folder=null, photos=[], lbList=[], lbIndex=0, currentStep='cull';
let lastRankSig='', renderedCount=0, photoIdx=0, lastStep=null, weightTimer=null, removedCount=0;
const CATS=[['aesthetic','Aesthetic'],['composition','Composition'],['technical','Technical'],['sharpness','Sharpness'],['color','Color']];
const catColor=(i,n)=>`hsl(${Math.round(i*360/(n||CATS.length))},80%,62%)`;
const CATCOLORS=CATS.map((_,i)=>catColor(i,CATS.length));
const DEFAULTS={aesthetic:30,composition:22,technical:20,sharpness:16,color:12};
let weights={...DEFAULTS};
const PEOPLE={{ people|tojson }};
let topn=50, peopleCoverage=false, suggestCrops=false, suggestBrighter=false, rankedFolder=null;   // rankedFolder: what Rank finished with
let strictness, adaptive, rescue, similarity;   // renderSettings() takes the defaults from the controls
let alike=PEOPLE.alike, alikeTimer=null, peopleRequest=0, peopleShown=false;
let peopleFolder=null;   // whose faces are all known, from People or from Rank
let runFolder=null, runCoverage=false;   // of the step that runs: both can change meanwhile
let culled=[], culledFolder=null;        // what Cull showed last, to go back to it
let optionsSent=true;    // whether the app has the options of this page. Not after following a step of another one

/* theme */
const tt=document.getElementById('themeToggle');
tt.onclick=()=>{const d=document.documentElement.getAttribute('data-theme')==='dark';
  document.documentElement.setAttribute('data-theme',d?'light':'dark');tt.textContent=d?'🌙':'☀️';};

/* ---- dates ---- */
/* When the photos of the chosen folder were taken, once the app has read it, and the part of it
   that is selected. The times are text, such as 2024-06-01T19:02:33, as the camera recorded them,
   and never converted. An empty `dateStart` or `dateEnd` is an open end. */
let dates=null, datesProgress=null, dateStart='', dateEnd='', dateTimer=null, dateRequest=0, rangeRequest=0;
const minuteOf=time=>time.slice(0,16);
const hasDates=()=>!!dates&&dates.folder===folder&&dates.sessions.length>0;
const firstMinute=()=>minuteOf(dates.sessions[0].first), lastMinute=()=>minuteOf(dates.sessions[dates.sessions.length-1].last);
const sayTime=time=>new Date(minuteOf(time)+'Z').toLocaleString(undefined,{dateStyle:'medium',timeStyle:'short',timeZone:'UTC'});
/* What a step gets. An end that leaves out no photo is not sent, so the full range also has the
   photos without a date and those that were added since. */
function selectedRange(){
  return hasDates()?{start:dateStart>firstMinute()?dateStart:null,end:dateEnd&&dateEnd<lastMinute()?dateEnd:null}:{start:null,end:null};
}
const sameRange=(a,b)=>a.start===b.start&&a.end===b.end;
const isNarrowed=()=>!sameRange(selectedRange(),{start:null,end:null});
function photosInRange(){
  if(!isNarrowed())return dates.total;
  const {start,end}=selectedRange();
  return dates.times.filter(t=>(!start||minuteOf(t)>=start)&&(!end||minuteOf(t)<=end)).length;
}
/* While a part of a date is missing, the field has no value, like an empty one. That must not
   become an open end: the last date stays selected, and nothing can start. */
const isUnfinished=id=>!!document.getElementById(id)?.validity.badInput;
const dateProblem=()=>!hasDates()?'':isUnfinished('startTime')||isUnfinished('endTime')?'A date or time is not complete.'
  :(dateStart||firstMinute())>(dateEnd||lastMinute())?'The start of the dates is after their end.':'';
/* Whether the selected dates keep `step` from starting. Says why. */
function datesRefused(step){
  const why=dateProblem()||(step==='cull'&&hasDates()&&!photosInRange()?'No photo is in the selected dates.':'');
  if(why)toast(why+' Nothing was started.','bad');
  return !!why;
}
/* Ask the app to read them. The path field changes with each key, so wait for a short pause. */
function loadDates(){
  const n=++dateRequest,asked=folder;
  clearTimeout(dateTimer);datesProgress=null;
  if(dates&&dates.folder!==asked){dates=null;dateStart=dateEnd='';}
  renderDates();
  if(!asked)return;
  const outdated=()=>n!==dateRequest;
  const follow=()=>fetch('/api/progress/dates').then(r=>r.json()).then(d=>{
    if(outdated())return;
    if(d.folder!==asked){dateTimer=setTimeout(ask,1000);return;}       // another tab has asked for its folder since
    if(d.running){datesProgress=d;if(!hasDates())renderDates();dateTimer=setTimeout(()=>follow().catch(()=>{}),300);return;}
    const {start,end}=selectedRange();       // the same folder again keeps what was selected
    datesProgress=null;dates=d;dateStart=start||'';dateEnd=end||'';
    renderDates();showUsedDates();});
  const ask=()=>fetch('/api/dates',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({folder:asked})})
    .then(r=>r.json()).then(d=>{if(!outdated()&&!d.error)return follow();}).catch(()=>{});
  dateTimer=setTimeout(ask,400);
}
function renderDates(){
  const box=document.getElementById('dateBox');if(!box)return;
  const known=dates&&dates.folder===folder;
  if(!hasDates()){
    const p=datesProgress;
    const text=p?`Reading when the photos were taken…${p.total?` ${p.done} of ${p.total}.`:''} You can start already, with all photos.`
      :known&&dates.error?dates.error+'. Cull uses all photos.':known&&dates.total?'No photo in this folder has a date, so Cull uses all of them.':'';
    box.innerHTML=text?`<div class="dates slider-value">📅 ${esc(text)}</div>`:'';
    return;}
  const those=dates.sessions,last=those.length-1,most=Math.max(...those.map(s=>s.count));
  const slider=(id,label)=>`<input type="range" id="${id}" min="0" max="${last}" step="1" aria-label="${label}">`;
  box.innerHTML=`<div class="wgroup dates" role="group" aria-label="When the photos were taken"><label>📅 When the photos were taken</label>
    ${last?`<div class="bars" aria-hidden="true">${those.map((s,i)=>`<i style="--at:${i/last};--of:${last+1};height:${Math.round(6+22*Math.sqrt(s.count/most))}px" title="${esc(sayTime(s.first)+' – '+sayTime(s.last)+' · '+(s.count===1?'1 photo':s.count+' photos'))}"></i>`).join('')}</div>
    <div class="handles">${slider('dateFrom','Start of the dates')}${slider('dateTo','End of the dates')}</div>`:''}
    <div class="times"><label for="startTime">From</label><input type="datetime-local" id="startTime" aria-describedby="dateProblem"><label for="endTime">To</label><input type="datetime-local" id="endTime" aria-describedby="dateProblem"></div>
    <div class="notice" id="dateProblem" role="status"></div>
    <div class="slider-value" id="dateCount" role="status"></div></div>`;
  const from=document.getElementById('dateFrom'),to=document.getElementById('dateTo');
  const start=document.getElementById('startTime'),end=document.getElementById('endTime');
  if(last){
    // Also replaces an unfinished date.
    from.oninput=()=>{start.value=dateStart=minuteOf(those[Math.min(from.value,to.value)].first);showDates();};
    to.oninput=()=>{end.value=dateEnd=minuteOf(those[Math.max(from.value,to.value)].last);showDates();};}
  start.oninput=()=>{if(!isUnfinished('startTime'))dateStart=start.value.slice(0,16);showDates();};
  end.oninput=()=>{if(!isUnfinished('endTime'))dateEnd=end.value.slice(0,16);showDates();};
  start.onblur=end.onblur=()=>showDates();
  showDates();
}
/* Everything that changes with the selected dates. */
function showDates(){
  if(!document.getElementById('dateCount'))return;
  const those=dates.sessions,last=those.length-1,start=dateStart||firstMinute(),end=dateEnd||lastMinute(),wrong=dateProblem();
  const unfinished=['startTime','endTime'].some(isUnfinished);
  // Not the field in which the user is typing, and not an unfinished date: it would be lost.
  [['startTime',start],['endTime',end]].forEach(([id,time])=>{const f=document.getElementById(id);
    if(f!==document.activeElement&&!isUnfinished(id))f.value=time;f.setAttribute('aria-invalid',unfinished?isUnfinished(id):!!wrong);});
  const n=photosInRange();
  if(last){
    // A time within a session belongs to it.
    let a=those.findIndex(s=>minuteOf(s.last)>=start),b=last;
    while(b>0&&minuteOf(those[b].first)>end)b--;
    if(a<0)a=last;
    document.querySelectorAll('.dates .bars i').forEach((bar,i)=>bar.classList.toggle('in',n>0&&!wrong&&i>=a&&i<=b));
    b=Math.max(a,b);
    [['dateFrom',a,start],['dateTo',b,end]].forEach(([id,i,time])=>{const h=document.getElementById(id);
      h.value=i;h.setAttribute('aria-valuetext',`${sayTime(time)}, session ${i+1} of ${last+1}`);});}
  document.getElementById('dateProblem').textContent=wrong?'⚠️ '+wrong:'';
  const {total,undated}=dates,narrowed=isNarrowed();
  document.getElementById('dateCount').textContent=wrong?'':(narrowed?`${n} of ${total} photos ${n===1?'is':'are'} in the range.`:total===1?'The only photo is in the range.':`All ${total} photos are in the range.`)
    +(undated?narrowed?` ${undated} without a date ${undated===1?'is':'are'} left out.`:` ${undated} of them ${undated===1?'has':'have'} no date.`:'');
}
const rangeText=r=>r.start&&r.end?`${sayTime(r.start)} – ${r.start.slice(0,10)===r.end.slice(0,10)?r.end.slice(11):sayTime(r.end)}`:r.start?`from ${sayTime(r.start)}`:r.end?`until ${sayTime(r.end)}`:'all';
function sayUsedDates(range){const line=document.getElementById('datesUsed');if(line)line.textContent=range?'📅 Dates: '+rangeText(range):'';}
/* In the steps after Cull: the dates that this step used or will use, which the app knows, and a
   note if those are not the selected ones any more. */
function showUsedDates(){
  const n=++rangeRequest,note=document.getElementById('datesChanged'),here=currentStep,asked=folder;
  if(here==='cull'||!asked||here==='finish'&&!isRanked()){note.textContent='';sayUsedDates(null);return;}
  fetch('/api/ranges?folder='+encodeURIComponent(asked)).then(r=>r.json()).then(d=>{
    if(n!==rangeRequest)return;
    const step=here==='finish'?'rank':here,about=d[step],selected=selectedRange();
    const used=step==='rank'&&!isRanked()?null:about.used, differs=r=>!!r&&!sameRange(r,selected);
    // Dedup doesn't show its last result again, so there it is about the next one.
    if(!isRunning)sayUsedDates((step==='dedup'?null:used)||about.next||selected);
    const name=x=>x[0].toUpperCase()+x.slice(1);
    note.textContent=differs(about.next)?`⚠️ The dates were changed. ${name(here)} uses those of the last ${name(about.from)}. Run ${name(about.from)} again to use the selected ones.`
      :differs(used)?`⚠️ The dates were changed after ${name(step)} ran. ${here==='finish'?'Run Rank again':'Press Start'} to use the selected ones.`:'';
  }).catch(()=>{});
}
/* Settings panels per step. After going back to the page or reloading it, a browser can put earlier
   values into the controls without an event, even those of another control. `autocomplete="off"`
   keeps it from doing so: what startStep() sends has to be what these controls show. */
function settingsHTML(step){
  if(step==='cull') return `<div id="dateBox"></div><div class="wgroup"><label>Strictness <b id="optVal">1.00</b></label>
      <input type="range" id="opt" min="0.6" max="1.6" step="0.05" value="1.0" autocomplete="off">
      <div class="slider-value">Lower = keep more · higher = stricter</div></div>
      <label class="check"><input type="checkbox" id="cAdaptive" checked autocomplete="off"> Adaptive thresholds (per folder)</label>
      <label class="check" style="margin-top:6px"><input type="checkbox" id="cRescue" checked autocomplete="off"> Quality rescue (protect soft but well-composed)</label>`;
  if(step==='dedup') return `<div class="wgroup"><label>Similarity threshold</label>
      <input type="range" id="opt" min="0.5" max="0.95" step="0.05" value="0.8" autocomplete="off">
      <div class="slider-value">Group when similarity ≥ <b id="optVal">0.80</b> · lower = more aggressive</div></div>
      <div class="wgroup" style="margin-top:10px"><label>RAW+JPG pairs (same frame)</label>
      <select id="pairMode">
        <option value="both">Keep both</option>
        <option value="raw">Keep RAW only</option>
        <option value="jpg">Keep JPG only</option>
      </select>
      <div class="slider-value">Same-name pairs (IMG_0001.CR2 + .JPG) collapse to one before dedup</div></div>`;
  if(step==='people') return `<div class="wgroup"><label for="alike">How alike faces must be <b id="alikeVal">${alike.toFixed(2)}</b></label>
      <input type="range" id="alike" min="${PEOPLE.min}" max="${PEOPLE.max}" step="0.01" value="${alike}">
      <div class="slider-value">Lower = different people can become one · higher = one person can appear as two</div></div>
      <div class="slider-value" style="margin-top:10px">Looks at all photos in the folder, or in the dates you selected in Cull, also at blurry ones and duplicates. Changes nothing in the other steps, unless People Coverage is on in Rank: then this slider and the people you ignore also change the selection.</div>
      <div id="faceData" style="margin-top:14px"></div>`;
  if(step==='finish') return `<label class="check"><input type="checkbox" id="suggestCrops" aria-describedby="cropsHelp"> Suggest crops</label>
    <div class="slider-value" id="cropsHelp" style="margin-top:4px">For photos in which the people are far away. You compare each suggestion with the whole photo and decide. Your originals never change.</div>
    <div class="notice" id="cropsProblem" role="status"></div>
    <label class="check" style="margin-top:10px"><input type="checkbox" id="suggestBrighter" aria-describedby="brighterHelp"> Suggest brighter faces</label>
    <div class="slider-value" id="brighterHelp" style="margin-top:4px">For photos in which the faces are dark, and much darker than the rest. You compare each photo with two brighter versions and decide. Your originals never change.</div>
    <div class="notice" id="brighterProblem" role="status"></div>`;
  // rank
  return `<div class="sidebar-title" style="margin-bottom:4px">⚖️ Scoring weights</div>
    <div class="panel-box" id="weightPanel"></div>
    <button class="btn-ghost" id="resetWeights" style="margin-top:8px">↺ Recommended defaults</button>
    <div class="wgroup" style="margin-top:10px"><label>Keep TOP N</label><input type="number" id="topn" min="1" max="500" value="50"></div>
    <label class="check"><input type="checkbox" id="peopleCoverage" aria-describedby="coverageHelp"> People Coverage: show everyone</label>
    <div class="slider-value" id="coverageHelp" style="margin-top:4px">Selects photos so that everyone who is recognised appears, twice if possible. You can ignore people in the People tab. Run Dedup first, so that similar photos count once. Needs people recognition.</div>
    <div class="notice" id="coverageProblem"></div>`;
}
function renderWeights(){
  const wp=document.getElementById('weightPanel'); if(!wp)return;
  wp.innerHTML=CATS.map(([k,lab])=>`<div class="wgroup"><label>${lab} <b id="wv_${k}">${weights[k]}</b></label>
     <input type="range" min="0" max="50" value="${weights[k]}" id="w_${k}"></div>`).join('');
  CATS.forEach(([k])=>{const el=document.getElementById('w_'+k);
    el.oninput=()=>{weights[k]=parseInt(el.value);document.getElementById('wv_'+k).textContent=el.value;scheduleReweight();};});
}
function scheduleReweight(){clearTimeout(weightTimer);weightTimer=setTimeout(selectAgain,140);}
/* Rank and Finish show the same TOP N, that of the last ranking. The app keeps it, and the
   page asks for it whenever one of them is opened. */
const showsRanking=step=>step==='rank'||step==='finish';
const isRanked=()=>!!folder&&folder===rankedFolder;
/* Everything that changes the selection without measuring anything. Resolves to whether
   the app has it. */
let selectRequest=0, selecting=Promise.resolve(true);
/* Sent with every request that needs it, because an earlier one can still be on its way. */
const chosenOptions=()=>({weights,topn,people_coverage:peopleCoverage,suggest_crops:suggestCrops,suggest_brighter:suggestBrighter,alike});
function selectAgain(){
  clearTimeout(weightTimer);weightTimer=null;optionsSent=true;
  const n=++selectRequest;
  return selecting=fetch('/api/weights',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify(chosenOptions())})
    .then(r=>r.json()).then(d=>{
      if(n!==selectRequest)return !d.error;   // outdated
      if(d.error){toast(d.error,'bad');return false;}
      // The app still has the ranking of the folder before, or none after a restart.
      if(isRunning?d.folder===runFolder:isRanked()&&d.folder===folder)renderRanking(d);
      else if(!isRunning&&isRanked()&&showsRanking(currentStep)){rankedFolder=null;activateStep(currentStep);}
      return true;})
    .catch(()=>{toast("The selection couldn't be updated. Is Photo Curator still running?",'bad');return false;});
}
/* ---- installing what People needs ---- */
/* People and Rank show the same box. Nothing is downloaded before the user presses the button.
   The download runs in the app, so it goes on when this page shows something else. */
let installTimer=null, installRequest=0;
function installPlace(){                     // where the box belongs now, or null
  if(currentStep==='people'&&!isRunning&&!peopleShown){
    const inside=document.querySelector('#gallery .install-place');
    if(inside)return inside;
    const g=document.getElementById('gallery');
    g.innerHTML='<div class="empty"><div class="icon">👥</div><div class="title"></div><div class="install-place"></div></div>';
    return g.querySelector('.install-place');}
  return currentStep==='rank'&&peopleCoverage?document.getElementById('coverageProblem'):null;
}
/* Ask the app what is missing, and show it. Returns whether something is. */
async function checkInstall(){
  const n=++installRequest;
  clearTimeout(installTimer);
  // In this order: if the download ends in between, the second answer knows the file.
  const s=await fetch('/api/progress/install').then(r=>r.json());
  const d=await fetch('/api/people/problem').then(r=>r.json());
  if(n===installRequest)showInstall(d,s);
  return !!d.problem;
}
function showInstall(d,s){
  const old=document.querySelector('.install');
  if(!d.problem&&!old)return;                // there was nothing to install
  const place=installPlace();
  if(!place)return;
  const state=!d.problem?'done':s.running?'running':!d.can_install?'broken':s.error?'failed':'offer';
  let box=place.querySelector('.install');
  if(!box||box.dataset.state!==state){
    const focused=!!box&&box.contains(document.activeElement);
    box=document.createElement('div');box.className='install';box.dataset.state=state;
    const files=(d.files||[]).map(f=>`<li>${esc(f.title)}: ${esc(f.size)} from ${esc(f.host)}, licence ${esc(f.licence)}</li>`).join('');
    const what=files&&`<p>Photo Curator can download what is missing:</p><ul>${files}</ul><p>The download says nothing about you or your photos. After that, everything works offline again.</p>`;
    box.innerHTML={
      offer:()=>`<p role="status">⚠️ ${esc(d.problem)}</p>${what}<button class="btn">${d.problem.includes('damaged')?'Install again':'Install'}</button>`,
      running:()=>`<p role="status">Downloading what People needs. You can use the other steps meanwhile.</p><div class="progress-bar" role="progressbar" aria-label="Download" aria-valuemin="0" aria-valuemax="100"><div class="progress-fill"></div></div><p class="install-text"></p><button class="btn stopping">Stop</button>`,
      failed:()=>`<p role="alert">⚠️ ${esc(s.error)}</p><button class="btn">Try again</button>
        <p style="margin-top:12px">Or install it by hand. Download this file, also on another computer:</p>${d.files.map(f=>`<code>${esc(f.url)}</code>`).join('')}
        <p>Put it into this folder without changing its name, and then press <b>Start</b>:</p><code>${esc(d.folder)}</code>`,
      broken:()=>`<p role="status">⚠️ ${esc(d.problem)}</p>`,
      done:()=>`<p role="status" tabindex="-1">✅ People recognition is installed. Press <b>Start</b> to use it.</p>`
    }[state]();
    place.replaceChildren(box);
    if(currentStep==='people')place.previousElementSibling.textContent=state==='done'?'People is ready':state==='broken'?"People can't be used":'People needs an extra file';
    const b=box.querySelector('button');       // not disabled meanwhile, or it would lose the focus
    if(b)b.onclick=()=>{if(b.dataset.busy)return;b.dataset.busy='1';state==='running'?stopInstall(b):startInstall(d,s);};
    if(focused)(b||box.querySelector('[tabindex]')||startBtn).focus();     // the keyboard keeps its place
    if(currentStep==='rank')box.scrollIntoView({block:'nearest'});
  }
  if(state==='running'){
    box.querySelector('.progress-fill').style.width=s.progress+'%';
    box.querySelector('.progress-bar').setAttribute('aria-valuenow',s.progress);
    box.querySelector('.install-text').textContent=s.status;
    installTimer=setTimeout(followInstall,400);}
}
function followInstall(){
  if(!document.querySelector('.install'))return;       // the user has opened another step
  checkInstall().catch(()=>{installTimer=setTimeout(followInstall,2000);});
}
function startInstall(d,s){
  installRequest++;                          // an answer from before is outdated
  showInstall(d,{running:true,progress:0,status:'Connecting…'});      // at once, or a quick error looks like nothing happened
  clearTimeout(installTimer);
  const b=document.querySelector('.install button');
  if(b)b.dataset.busy='1';                   // nothing to stop yet
  fetch('/api/install/people',{method:'POST'}).then(r=>r.json()).then(r=>{if(r.error)toast(r.error,'bad');return checkInstall();})
    .catch(()=>{toast("The download couldn't be started. Is Photo Curator still running?",'bad');showInstall(d,s);})
    .finally(()=>{if(b)delete b.dataset.busy;});
}
function stopInstall(b){
  b.textContent='Stopping…';
  fetch('/api/stop/install',{method:'POST'}).catch(()=>{delete b.dataset.busy;b.textContent='Stop';});
}
/* Without what People Coverage needs, offer to install it. Returns whether it is missing. */
async function checkCoverage(){return peopleCoverage?checkInstall():false;}
/* What suggestions need is part of the app, so it is only missing if that is damaged. Each
   switch says why it can't be used. Returns whether one that is on can't. */
async function checkSuggestions(){
  const check=async(kind,isOn)=>{
    if(!isOn())return false;
    const {problems}=await fetch(`/api/${kind}/problems`).then(r=>r.json()), box=document.getElementById(kind+'Problem');
    if(box&&isOn())box.innerHTML=problems.map(p=>`⚠️ ${esc(p)}`).join('<br>');
    if(box&&problems.length)box.scrollIntoView({block:'nearest'});
    return problems.length>0;};
  return (await Promise.all([check('crops',()=>suggestCrops),check('brighter',()=>suggestBrighter)])).includes(true);
}
const suggests=()=>suggestCrops||suggestBrighter;
function applyStepStats(){
  // Show only the stat rows relevant to the current step so irrelevant zeros
  // (e.g. Sharp/Blurry/Unique while Ranking) don't look like errors.
  document.querySelectorAll('.stat-row[data-steps]').forEach(row=>{
    row.style.display=row.dataset.steps.split(' ').includes(currentStep)?'':'none';
  });
}
function renderSettings(){
  applyStepStats();
  document.getElementById('settingsPanel').innerHTML=(currentStep==='cull'?'':'<div class="slider-value" id="datesUsed"></div>')+settingsHTML(currentStep);
  renderDates();
  const opt=document.getElementById('opt'),val=document.getElementById('optVal');
  if(opt){
    const set=currentStep==='cull'?strictness:similarity;
    if(set!==undefined)opt.value=set;
    const keep=()=>{const n=parseFloat(opt.value);if(currentStep==='cull')strictness=n;else similarity=n;val.textContent=n.toFixed(2);};
    keep();opt.oninput=keep;}
  if(currentStep==='cull'){
    const ad=document.getElementById('cAdaptive'),rs=document.getElementById('cRescue');
    if(adaptive!==undefined){ad.checked=adaptive;rs.checked=rescue;}
    const keep=()=>{adaptive=ad.checked;rescue=rs.checked;};
    keep();ad.onchange=rs.onchange=keep;}
  const pm=document.getElementById('pairMode');
  if(pm){pm.value=pairMode;pm.onchange=()=>{pairMode=pm.value;};}
  const al=document.getElementById('alike');
  if(al)al.oninput=()=>{alike=parseFloat(al.value);document.getElementById('alikeVal').textContent=alike.toFixed(2);
    clearTimeout(alikeTimer);if(peopleShown)alikeTimer=setTimeout(loadPeople,140);};
  if(currentStep==='rank'){renderWeights();
    const tn=document.getElementById('topn'),pc=document.getElementById('peopleCoverage');
    tn.value=topn;
    tn.oninput=()=>{const n=Number(tn.value);if(Number.isInteger(n)&&n>=1&&n<=500){topn=n;scheduleReweight();}};
    tn.onchange=()=>{tn.value=topn;};      // what isn't a number from 1 to 500 doesn't count
    pc.checked=peopleCoverage;
    pc.onchange=()=>{peopleCoverage=pc.checked;document.getElementById('coverageProblem').innerHTML='';
      checkCoverage();selectAgain();};
    checkCoverage();
    const rw=document.getElementById('resetWeights');if(rw)rw.onclick=()=>{weights={...DEFAULTS};renderWeights();scheduleReweight();};}
  if(currentStep==='people')offerDeletingFaces();
  if(currentStep==='finish'){
    const sc=document.getElementById('suggestCrops'),sb=document.getElementById('suggestBrighter');
    sc.checked=suggestCrops;sb.checked=suggestBrighter;
    const changed=kind=>{document.getElementById(kind+'Problem').innerHTML='';
      showStartBtn();checkSuggestions();selectAgain();};
    sc.onchange=()=>{suggestCrops=sc.checked;changed('crops');};
    sb.onchange=()=>{suggestBrighter=sb.checked;changed('brighter');};
    checkSuggestions();}
}

/* Switch the visible step (used by tab clicks AND God mode). */
function activateStep(step){
  currentStep=step;
  document.querySelectorAll('.step').forEach(x=>{const on=x.dataset.step===step;
    x.classList.toggle('active',on);if(on)x.setAttribute('aria-current','step');else x.removeAttribute('aria-current');});
  renderSettings();showStartBtn();
  document.getElementById('progressWrap').style.display='none';  // clear stale summary
  const again=showsRanking(step)&&isRanked();     // then the answer fills the gallery
  document.getElementById('gallery').innerHTML=again?'':emptyHTML(currentStep);
  photos=step==='cull'&&folder&&folder===culledFolder?culled:[];
  lastRankSig='';lastCullSig='';renderedCount=0;photoIdx=0;lastStep=null;
  gPage=0;lastGallerySig='';gItems=[];document.getElementById('pager').style.display='none';
  setupFilterBar();
  peopleShown=false;
  clearRanking();
  if(photos.length){
    renderCullStep(photos);document.getElementById('sImages').textContent=photos.length;
    [['sSharp','sharp'],['sSoft','soft'],['sBlurry','blurry']].forEach(([id,tier])=>{
      document.getElementById(id).textContent=photos.filter(p=>p.tier===tier).length;});}
  if(step==='people'){if(folder&&folder===peopleFolder)loadPeople();else checkInstall();}
  // Other weights, the slider and the ignored people in People, and marks in Cull can have
  // changed the TOP N since it was last shown.
  if(again)selectAgain();
  showUsedDates();
}
/* Another folder was chosen. The ranking and the dates belong to one folder. */
function chooseFolder(f){
  const before=isRanked();folder=f;loadDates();
  if(!isRunning&&showsRanking(currentStep)&&before!==isRanked())activateStep(currentStep);
  else showUsedDates();
}
/* step tabs (blocked while a step is running) */
document.querySelectorAll('.step').forEach(t=>t.onclick=()=>{
  if(isRunning){toast('Stop the current step first.','bad');return;}
  activateStep(t.dataset.step);
});
renderSettings();

/* cull filter chips */
let cullFilter='all', cullType='all', pairMode='both', lastFmtSig='';
function setupFilterBar(){
  const bar=document.getElementById('filterBar');
  if(currentStep==='cull'){
    const opts=[['all','All'],['sharp','Sharp'],['soft','Soft ★'],['blurry','Blurry']];
    // Per-format chips (NEF, CR2, ARW, ...) built from what's actually loaded.
    const rawFmts=[...new Set(photos.filter(p=>p.raw).map(p=>p.fmt||'RAW'))].sort();
    const hasHeic=photos.some(p=>p.heic);
    const types=[['all','All types'],['raw','RAW only'],['jpg','JPG only'],
      ...(hasHeic?[['heic','HEIC only']]:[]),
      ...(rawFmts.length>1?rawFmts.map(f=>['ext:'+f.toLowerCase(),f+' only']):[])];
    if(!types.some(([k])=>k===cullType))cullType='all';
    bar.style.display='flex';
    bar.innerHTML=opts.map(([k,l])=>`<button class="chip${k===cullFilter?' active':''}" data-f="${k}">${l}</button>`).join('')
      +`<span class="chip-sep"></span>`
      +types.map(([k,l])=>`<button class="chip${k===cullType?' active':''}" data-t="${k}">${l}</button>`).join('');
    bar.querySelectorAll('.chip[data-f]').forEach(c=>c.onclick=()=>{cullFilter=c.dataset.f;
      bar.querySelectorAll('.chip[data-f]').forEach(x=>x.classList.toggle('active',x.dataset.f===cullFilter));
      renderCullStep(photos);});
    bar.querySelectorAll('.chip[data-t]').forEach(c=>c.onclick=()=>{cullType=c.dataset.t;
      bar.querySelectorAll('.chip[data-t]').forEach(x=>x.classList.toggle('active',x.dataset.t===cullType));
      renderCullStep(photos);});
    return;
  }
  // In Finish, renderRanking() shows them together with the photos. Each one is a switch.
  bar.innerHTML=currentStep!=='finish'?'':Object.entries(SUGGESTED).map(([kind,{label}])=>
    `<button class="chip${finishFilter.has(kind)?' active':''}" data-kind="${kind}" aria-pressed="${finishFilter.has(kind)}">${label}</button>`).join('');
  bar.querySelectorAll('.chip').forEach(c=>c.onclick=()=>{
    const kind=c.dataset.kind,on=!finishFilter.has(kind);
    if(on)finishFilter.add(kind);else finishFilter.delete(kind);
    c.classList.toggle('active',on);c.setAttribute('aria-pressed',on);
    renderRank(ranked);showReview();});
  bar.style.display='none';
}
setupFilterBar();
document.getElementById('gallery').innerHTML=emptyHTML(currentStep);  // step explainer on load

/* shortcuts */
function sdLabel(p){const parts=p.split(/[\\/]/).filter(Boolean);
  const tail=parts.slice(-2).join('/');
  const m=/^([A-Za-z]:)/.exec(p);return m?m[1]+' '+tail:tail;}
function loadShortcuts(){fetch('/api/shortcuts').then(r=>r.json()).then(d=>{
  let h='';(d.sd||[]).forEach(o=>{const p=(typeof o==='string')?o:o.path;
    const br=(o&&o.brand)?(' · '+o.brand):'';
    h+=`<button class="shortcut" data-p="${esc(p)}"><span class="tag sd">SD${br}</span>${esc(sdLabel(p))}</button>`;});
  (d.recent||[]).slice(0,4).forEach(p=>h+=`<button class="shortcut" data-p="${esc(p)}"><span class="tag recent">RECENT</span>${esc(sdLabel(p))}</button>`);
  if(d.rawpy===false)h=`<div style="background:#fff3cd;border:1px solid #ffc107;border-radius:8px;`
    +`padding:8px 10px;font-size:11px;line-height:1.5;margin-bottom:6px">⚠️ <b>RAW support off</b> — `
    +`rawpy is not installed, so CR2/NEF/ARW/DNG files are skipped.<br>`
    +`Run <code>pip install rawpy</code> and restart.</div>`+h;
  if(d.heif===false)h=`<div style="background:#fff3cd;border:1px solid #ffc107;border-radius:8px;`
    +`padding:8px 10px;font-size:11px;line-height:1.5;margin-bottom:6px">⚠️ <b>HEIC support off</b> — `
    +`pillow-heif is not installed, so iPhone .heic files are skipped.<br>`
    +`Run <code>pip install pillow-heif</code> and restart.</div>`+h;
  if(!(d.sd||[]).length)h+=`<div style="font-size:11px;color:var(--muted);margin-top:6px">No memory card detected \u2014 insert one (it appears here automatically) or use Browse.</div>`;
  document.getElementById('shortcuts').innerHTML=h;
  document.querySelectorAll('.shortcut').forEach(b=>b.onclick=()=>{chooseFolder(b.dataset.p);document.getElementById('folderInput').value=folder;});});}
loadShortcuts();
setInterval(()=>{if(!document.hidden)loadShortcuts();},8000);  // pick up a card inserted later
document.getElementById('folderInput').oninput=e=>chooseFolder(e.target.value.trim());
document.getElementById('browseBtn').onclick=()=>fetch('/api/browse',{method:'POST'}).then(r=>r.json()).then(d=>{
  if(d.error)toast(d.error,'bad');
  if(d.folder){chooseFolder(d.folder);document.getElementById('folderInput').value=folder;loadShortcuts();}});

/* start / stop (the same button toggles) */
let isRunning=false, runningStep=null;
const startBtn=document.getElementById('startBtn');
function setStartBtn(running){
  isRunning=running;
  startBtn.textContent=running?'■ Stop':'🚀 Start';
  startBtn.classList.toggle('stopping',running);
  showStartBtn();
}
/* In Finish, there is only something to start if an improvement is on and the folder is ranked. */
function showStartBtn(){startBtn.hidden=currentStep==='finish'&&!isRunning&&!(suggests()&&isRanked());}
/* The page shows a step that runs from now on, or one that ran already, for the folder f. */
function showRunning(step,f){
  runningStep=step;runFolder=f;runCoverage=peopleCoverage;
  document.getElementById('progressWrap').style.display='block';
  document.getElementById('progressFill').style.width='0';document.getElementById('progressText').textContent='…';
  if(step!=='finish'){                     // which keeps the TOP N as it is
    document.getElementById('gallery').innerHTML='';
    lastRankSig='';lastCullSig='';renderedCount=0;photoIdx=0;lastStep=step;
    gPage=0;lastGallerySig='';document.getElementById('pager').style.display='none';
    peopleShown=false;
    clearRanking();
    if(step==='people')peopleFolder=null;else rankedFolder=null;
    if(step==='cull')culledFolder=null;
    selectRequest++;                       // an answer about the last ranking is outdated
  }
  setStartBtn(true);
  if(step==='people')document.getElementById('sPeople').textContent=0;
}
const stepName=step=>step[0].toUpperCase()+step.slice(1);
function startStep(step){
  const before=[rankedFolder,culledFolder,peopleFolder];
  showRunning(step,folder);
  // Carry the Cull file-type filter (RAW only / JPG only) into Dedup & Rank.
  if((step==='dedup'||step==='rank')&&cullType!=='all'){
    const tl=cullType.startsWith('ext:')?cullType.slice(4).toUpperCase():cullType.toUpperCase();
    toast('Continuing with '+tl+' files only — switch the Cull filter to "All types" to include everything','');
  }
  fetch('/api/run/'+step,{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({folder,opt:step==='cull'?strictness:step==='dedup'?similarity:0,
      adaptive:step==='cull'?adaptive:true, rescue:step==='cull'?rescue:true,
      ftype:step==='cull'?'all':cullType,
      pair:step==='cull'?'both':pairMode,
      ...selectedRange(),...chosenOptions()})})
    .then(r=>r.json().then(d=>({d,busy:r.status===409})))
    // No connection, or an error in the app, whose answer is not JSON.
    .catch(()=>({d:{error:`${godMode?'God Mode stopped, because ':''}${stepName(step)} couldn't be started. Is Photo Curator still running?`}})).then(({d,busy})=>{
      if(busy){refuseStep(step,d.error+(d.folder===folder?'':'. Its folder: '+d.folder),before,d);return;}
      if(d.error){refuseStep(step,d.error,before);return;}
      if(showsRanking(step))optionsSent=true;
      follow(step);});
}
/* The run never started, so all results are as before. `busy` says which step runs instead. */
function refuseStep(step,reason,before,busy){
  toast(reason,'bad');
  runningStep=null;[rankedFolder,culledFolder,peopleFolder]=before;setStartBtn(false);
  if(busy)joinStep(busy.running,busy.folder);
  else if(showsRanking(step))activateStep(step);
  else{                                    // not activateStep(), which draws the settings of the step anew
    document.getElementById('progressWrap').style.display='none';
    document.getElementById('gallery').innerHTML=emptyHTML(step);
    if(step==='cull'&&folder===culledFolder)renderCullStep(culled);
    if(step==='people'){if(folder===peopleFolder)loadPeople();else checkInstall();}}
  if(godResolve){const r=godResolve;godResolve=null;godAbort=true;r();}
}
function follow(step,joined=false){
  if(['cull','dedup','rank'].includes(step))finishFilter.clear();          // the ranking is gone
  setTimeout(()=>poll(step,joined),200);
}
/* This step was running already, for the folder f: it was started before this page was loaded, or
   in another window. So it has the options of that page, and this one doesn't send its own, as
   activateStep() would for a folder that is ranked. Finish only runs for the folder that is
   ranked. */
function joinStep(step,f){
  if(showsRanking(step))rankedFolder=null;
  activateStep(step);showRunning(step,f);
  optionsSent=runCoverage=false;
  if(step==='finish')rankedFolder=f;
  follow(step,true);
}
function doStart(){
  if(!folder){toast('Pick a folder first','bad');return;}
  if(currentStep!=='finish'&&datesRefused(currentStep))return;       // Finish has its photos already
  startStep(currentStep);
}
function doStop(){
  if(!runningStep)return;
  startBtn.textContent='Stopping…';startBtn.disabled=true;
  fetch('/api/stop/'+runningStep,{method:'POST'}).finally(()=>{startBtn.disabled=false;});
}
startBtn.onclick=()=>{ isRunning?doStop():doStart(); };

/* ---- God mode: run Cull → Dedup → Rank back-to-back, and go on to Finish ---- */
let godMode=false, godAbort=false, godResolve=null;
const godBtn=document.getElementById('godBtn');
function setGodBtn(on){ godBtn.textContent=on?'■ Stop God Mode':'⚡ God Mode · Run All'; godBtn.classList.toggle('stopping',on); }
async function godRun(){
  if(!folder){toast('Pick a folder first','bad');return;}
  if(isRunning){toast('Stop the current step first.','bad');return;}
  if(datesRefused('cull'))return;
  // Else the user would only find out after Cull and Dedup.
  let coverageMissing,suggestionsMissing;
  try{
    coverageMissing=await checkCoverage();
    suggestionsMissing=!coverageMissing&&await checkSuggestions();
  }catch{                                    // no connection, or an answer that is not JSON
    toast("God Mode couldn't be started. Is Photo Curator still running?",'bad');
    return;}
  if(coverageMissing){
    activateStep('rank');
    toast('People Coverage needs people recognition, which can\'t be used. Nothing was started.','bad');
    return;}
  if(suggestionsMissing){
    activateStep('finish');
    toast('The suggestions in Finish need a file that can\'t be used. Nothing was started.','bad');
    return;}
  if(isRunning||godMode)return;
  godMode=true;godAbort=false;setGodBtn(true);startBtn.disabled=true;
  const chosen=folder,improve=suggests();
  try{
    for(const step of ['cull','dedup','rank','finish']){
      if(folder!==chosen&&!godAbort){godAbort=true;toast('You chose another folder, so God Mode stopped.','bad');}
      if(godAbort)break;
      if(step==='finish'&&!ranked.length)return;       // Rank says why
      activateStep(step);
      if(step==='finish'&&!improve)continue;
      const ended=await new Promise(res=>{ godResolve=res; startStep(step); });
      if(!godAbort&&ended.outcome!=='finished'){
        const name=stepName(step);
        godAbort=true;
        toast(ended.outcome==='failed'?`God Mode stopped, because ${name} failed. ${ended.status}`:`God Mode stopped, because ${name} was stopped.`,'bad');}
    }
    if(folder!==chosen&&!godAbort){godAbort=true;toast('You chose another folder, so God Mode stopped.','bad');}
    if(!godAbort)toast('✨ God mode complete — your TOP photos are ready to export','good');
  } finally {
    godMode=false;setGodBtn(false);startBtn.disabled=false;
    // The photos on the page are those of the folder before.
    if(folder!==chosen&&showsRanking(currentStep))activateStep(currentStep);
  }
}
godBtn.onclick=()=>{
  if(godMode){ godAbort=true; doStop(); toast('Stopping God mode…','bad'); }
  else godRun();
};
/* The page can't follow the step any more. It may still run: then the next Start is refused, and
   leads back to it. So nothing counts as done, and what the page shows of it stays. */
function loseStep(step,joined){
  const lost='the connection to Photo Curator was lost';
  toast(godMode?`God Mode stopped, because ${lost} during ${stepName(step)}. Is it still running?`:`${lost[0].toUpperCase()+lost.slice(1)}. Is it still running?`,'bad');
  document.getElementById('progressText').textContent='The connection was lost.';
  runningStep=null;setStartBtn(false);
  if(folder!==runFolder&&!godMode&&(joined||showsRanking(step)))activateStep(step);      // another one is chosen
  if(godResolve){const r=godResolve;godResolve=null;godAbort=true;r();}
}
/* `failed` says how many requests in a row had no usable answer. One alone means little, so it
   tries twice more, after a longer wait each time. */
function poll(step,joined,failed=0){
  fetch('/api/progress/'+step).then(r=>r.json()).catch(()=>null).then(d=>{
    if(!d){
      if(failed<2)setTimeout(()=>poll(step,joined,failed+1),1000*(failed+1));
      else loseStep(step,joined);
      return;}
    document.getElementById('progressFill').style.width=d.progress+'%';
    document.getElementById('progressText').textContent=d.status;
    if(d.range)sayUsedDates(d.range);
    const st=d.stats||{};
    if('images'in st)document.getElementById('sImages').textContent=st.images;
    if('sharp'in st)document.getElementById('sSharp').textContent=st.sharp;
    if('blurry'in st)document.getElementById('sBlurry').textContent=st.blurry;
    if('soft'in st)document.getElementById('sSoft').textContent=st.soft;
    if('groups'in st)document.getElementById('sGroups').textContent=st.groups;
    if('faces'in st)document.getElementById('sFaces').textContent=st.faces;
    if(step==='people'){if(!d.running&&!(joined&&folder!==runFolder))loadPeople();}
    else if(showsRanking(step))renderRanking(d);
    else if(step==='cull')renderCullStep(d.photos||[]);
    else renderGallery(d.photos||[]);
    if(d.running)setTimeout(()=>poll(step,joined),300);
    else{
      // Finished: keep the summary line visible (full bar + "Done in … · Sharp
      // N (x%) / Soft … / Blurry …") instead of hiding it.
      document.getElementById('progressFill').style.width='100%';
      runningStep=null;
      if(step==='rank')rankedFolder=d.folder;
      if(step==='cull'){culledFolder=runFolder;culled=photos;}
      setStartBtn(false);
      if(d.progress===100&&(step==='people'||step==='rank'&&(runCoverage||d.coverage&&d.coverage.applied)))peopleFolder=runFolder;
      if(showsRanking(step))showExportControls();
      if(folder!==runFolder&&!godMode&&(joined||showsRanking(step))){      // another one is chosen
        if(joined)for(const kind in st){const id='s'+kind[0].toUpperCase()+kind.slice(1);document.getElementById(id).textContent=0;}
        activateStep(step);}
      else if(step==='finish'&&optionsSent)selectAgain();      // for what was changed just now
      showUsedDates();
      // God mode: let the orchestrator advance to the next step, or stop.
      if(godResolve){const r=godResolve;godResolve=null;r(d);}}
  });
}

/* ---- radar ---- */
function radarSVG(metrics,size=210){
  const cx=size/2,cy=size/2,R=size/2-30,n=metrics.length;
  const ang=i=>-Math.PI/2+i*2*Math.PI/n,pt=(i,r)=>[cx+Math.cos(ang(i))*r,cy+Math.sin(ang(i))*r];
  let grid='';[0.25,0.5,0.75,1].forEach(f=>{const p=metrics.map((m,i)=>pt(i,R*f).map(v=>v.toFixed(1)).join(',')).join(' ');grid+=`<polygon points="${p}" fill="none" stroke="rgba(255,255,255,.18)"/>`;});
  const col=i=>catColor(i,n);
  let sp='',lb='';metrics.forEach((m,i)=>{const[x,y]=pt(i,R);sp+=`<line x1="${cx}" y1="${cy}" x2="${x.toFixed(1)}" y2="${y.toFixed(1)}" stroke="rgba(255,255,255,.18)"/>`;
    const[lx,ly]=pt(i,R+15);lb+=`<text x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" font-size="9.5" font-weight="600" fill="${col(i)}" text-anchor="middle" dominant-baseline="middle">${m.label}</text>`;});
  // data vertices + a full multi-colour fill: each wedge blends its two corner colours
  const dpt=metrics.map((m,i)=>pt(i,R*Math.max(0,Math.min(1,(m.value||0)/100))));
  const uid='rg'+(radarSVG._n=(radarSVG._n||0)+1);
  let defs='',fill='';
  for(let i=0;i<n;i++){const j=(i+1)%n;const[ax,ay]=dpt[i],[bx,by]=dpt[j];const gid=uid+'_'+i;
    defs+=`<linearGradient id="${gid}" gradientUnits="userSpaceOnUse" x1="${ax.toFixed(1)}" y1="${ay.toFixed(1)}" x2="${bx.toFixed(1)}" y2="${by.toFixed(1)}"><stop offset="0" stop-color="${col(i)}"/><stop offset="1" stop-color="${col(j)}"/></linearGradient>`;
    fill+=`<polygon points="${cx},${cy} ${ax.toFixed(1)},${ay.toFixed(1)} ${bx.toFixed(1)},${by.toFixed(1)}" fill="url(#${gid})" fill-opacity=".5" stroke="none"/>`;}
  const dp=dpt.map(p=>p.map(v=>v.toFixed(1)).join(',')).join(' ');
  return `<svg viewBox="0 0 ${size} ${size}" width="${size}" height="${size}"><defs>${defs}</defs>${grid}${sp}${fill}<polygon points="${dp}" fill="none" stroke="rgba(255,255,255,.65)" stroke-width="1.5"/>${lb}</svg>`;
}

/* ---- renderers ---- */
const EMPTY='<div class="empty"><div class="icon">🎞️</div><div>No results</div></div>';
function emptyHTML(step){
  const C={
    cull:['✂️','Step 1 · Cull','Drop the out-of-focus shots before anything else.',
      ['🔍 Measures real sharpness — haze &amp; night skies aren’t mistaken for blur',
       '🟢 Sharp &nbsp;·&nbsp; 🟠 Soft (recoverable) &nbsp;·&nbsp; 🔴 Blurry',
       '📁 Pick a folder, then press <b>Start</b>']],
    dedup:['🪢','Step 2 · Dedup','Collapse burst sequences down to a single best frame.',
      ['📸 Near-identical shots are grouped automatically',
       '⭐ The sharpest frame wins — labelled “Best of N”',
       '🚀 Press <b>Start</b> — uses your Cull keepers, or the whole folder']],
    rank:['🏆','Step 3 · Rank','Surface your very best photos.',
      ['🎯 Scores composition, lighting, focus, color &amp; contrast',
       '🥇 Shows your TOP N with a per-photo radar chart',
       '🚀 Press <b>Start</b>, then go on to <b>Finish</b> to export them']],
    finish:['🎁','Step 4 · Finish','Improve and export your TOP photos.',
      ['🏆 First, this folder has to be ranked: run <b>Rank</b>, or <b>God Mode</b> for everything',
       '✂️ Suggests closer crops and brighter faces, if you switch that on. You decide about each one',
       '⬇️ Exports your TOP N. Your originals never change']],
    people:['👥','People','See who is in which photos.',
      ['🙂 Finds the faces in all photos, and shows the same person in one row',
       '🔒 No names, and nothing leaves your computer',
       '📁 Pick a folder, then press <b>Start</b>']]
  };
  const c=C[step]||C.cull;
  return `<div class="empty"><div class="icon">${c[0]}</div>
    <div class="title">${c[1]}</div><p>${c[2]}</p>
    <div class="lines">${c[3].map(l=>`<div>${l}</div>`).join('')}</div></div>`;
}
function cullCard(p){
  const i=photoIdx++;const path=String(p.path).replace(/"/g,'&quot;');
  const isDedup=currentStep==='dedup';
  // Dedup: the badge tells you this frame won a burst ("Best of N"); the info
  // line says how many near-duplicates were set aside. The raw sharpness number
  // (used only to pick the winner) is no longer shown — it wasn't meaningful.
  const g=p.group||1;
  const badge=isDedup
    ? `<div class="badge good">${g>1?('★ Best of '+g):'KEPT'}</div>`
    : (p.badge?`<div class="badge ${p.badgeType}">${p.badge}</div>`:'');
  const toggle=currentStep==='cull'?`<button class="status-toggle" data-path="${path}">${p.kept?'→ Blurry':'✓ Keep'}</button>`:'';
  const cls=p.kept?'kept':(p.rejected?'rejected':'');
  const info=isDedup
    ? `<div class="photo-score" style="font-weight:500;opacity:.75">${g>1?((g-1)+' similar set aside'):'Original'}</div>`
    : `<div class="photo-score">${p.score}</div>`;
  return `<div class="photo-card ${cls}" data-i="${i}" data-path="${path}">${badge}${toggle}
    <img class="photo-img" src="${p.thumb}" loading="lazy" decoding="async">
    <div class="photo-info"><div class="pi-row"><span class="photo-name">${esc(p.name)}</span></div>${info}</div></div>`;
}
let lastGallerySig='', gPage=0, gItems=[];
const PAGE_SIZE=400;
function renderGallery(items){   /* dedup: paginated + reconciling (order-stable) */
  gItems=items;photos=items;const g=document.getElementById('gallery');
  if(lastStep!==currentStep){g.innerHTML='';lastGallerySig='';lastStep=currentStep;gPage=0;}
  if(!items.length){g.innerHTML=EMPTY;lastGallerySig='';renderedCount=0;updatePager();document.getElementById('sShowing').textContent=0;return;}
  const pages=Math.max(1,Math.ceil(items.length/PAGE_SIZE));
  if(gPage>=pages)gPage=pages-1;if(gPage<0)gPage=0;
  const start=gPage*PAGE_SIZE,end=Math.min(items.length,start+PAGE_SIZE);
  const slice=items.slice(start,end);
  // Signature includes the page + group size so paging and growing clusters
  // ("Best of N") always re-render; reconcile within.
  const sig=gPage+'#'+slice.map(p=>p.path+':'+(p.group||1)).join('|');
  if(sig===lastGallerySig){updatePager();document.getElementById('sShowing').textContent=items.length;return;}
  lastGallerySig=sig;
  const emp=g.querySelector('.empty');if(emp)emp.remove();
  // Reuse existing card nodes by path so reordering/paging never duplicates
  // thumbnails or reloads images. data-i keeps the GLOBAL index (lightbox).
  const existing={};g.querySelectorAll('.photo-card').forEach(n=>existing[n.dataset.path]=n);
  const frag=document.createDocumentFragment();
  slice.forEach((p,k)=>{const i=start+k;const key=String(p.path);let node=existing[key];
    if(node){
      // Keep reused cards in sync. For Dedup show "Best of N"/"no duplicates"
      // (never the raw sharpness number); the badge updates as clusters grow.
      const g=p.group||1;
      const b=node.querySelector('.badge');
      const sc=node.querySelector('.photo-score');
      if(b)b.textContent=(g>1?('★ Best of '+g):'KEPT');
      if(sc)sc.textContent=(g>1?((g-1)+' similar set aside'):'Original');
      node.dataset.i=i;delete existing[key];}
    else{const w=document.createElement('div');w.innerHTML=cullCard(p);node=w.firstElementChild;node.dataset.i=i;}
    frag.appendChild(node);});
  Object.values(existing).forEach(n=>n.remove());g.appendChild(frag);
  renderedCount=slice.length;updatePager();
  document.getElementById('sShowing').textContent=items.length;
}
function updatePager(){
  const pager=document.getElementById('pager');if(!pager)return;
  const total=gItems.length,pages=Math.max(1,Math.ceil(total/PAGE_SIZE));
  if(currentStep!=='dedup'||total<=PAGE_SIZE){pager.style.display='none';return;}
  const start=gPage*PAGE_SIZE+1,end=Math.min(total,(gPage+1)*PAGE_SIZE);
  pager.style.display='flex';
  pager.innerHTML=`<button id="pgPrev" ${gPage===0?'disabled':''}>← Prev</button>`
    +`<span>Page ${gPage+1} / ${pages} · ${start}–${end} of ${total}</span>`
    +`<button id="pgNext" ${gPage>=pages-1?'disabled':''}>Next →</button>`;
  document.getElementById('pgPrev').onclick=()=>{if(gPage>0){gPage--;lastGallerySig='';renderGallery(gItems);window.scrollTo(0,0);}};
  document.getElementById('pgNext').onclick=()=>{if(gPage<pages-1){gPage++;lastGallerySig='';renderGallery(gItems);window.scrollTo(0,0);}};
}
const COVER_LABEL=p=>[p.for_coverage?'For coverage':'',p.blurred_face?'Blurred face':''].filter(Boolean).join(' · ');
const COVER_TITLE=p=>[p.for_coverage?'Selected so that everyone appears':'',
  p.blurred_face?'Someone has no sharper face in another photo':''].filter(Boolean).join('. ');
/* The suggestions that are still to be decided. The labels, the numbers and the filters in
   Finish all follow from this. */
const SUGGESTED={crop:{label:'Crop suggested',open:p=>!!p.crops&&!p.cropped},
  light:{label:'Dark faces',open:p=>!!p.brighter&&!p.brighter.accepted&&!p.brighter.kept}};
/* The filters in Finish that are on. They only change what is shown, not the TOP N. */
const finishFilter=new Set();
const isShown=p=>currentStep!=='finish'||!finishFilter.size||[...finishFilter].some(kind=>SUGGESTED[kind].open(p));
/* Only Finish shows improvements: the scores in Rank are for the photo as it is. */
const CROP_LABEL=p=>currentStep!=='finish'?'':p.cropped?'Cropped':SUGGESTED.crop.open(p)?SUGGESTED.crop.label:'';
const LIGHT_LABEL=p=>currentStep!=='finish'||!p.brighter?'':p.brighter.accepted?'Brightened':SUGGESTED.light.open(p)?SUGGESTED.light.label:'';
const RANK_THUMB=p=>currentStep==='finish'&&p.accepted_thumb||p.thumb;
const improvable=p=>!!(p.crops||p.brighter&&!p.brighter.kept);
function rankCard(p,idx){const path=String(p.path).replace(/"/g,'&quot;');
  return `<div class="photo-card kept" data-i="${idx}" data-path="${path}"><div class="rank-num">${p.rank!=null?p.rank:idx+1}</div>
    <div class="badge cover" title="${COVER_TITLE(p)}"${COVER_LABEL(p)?'':' hidden'}>${COVER_LABEL(p)}</div>
    <div class="thumb"><img class="photo-img" src="${esc(RANK_THUMB(p))}" loading="lazy" decoding="async">
      <div class="marks"><div class="badge crop"${CROP_LABEL(p)?'':' hidden'}>${CROP_LABEL(p)}</div><div class="badge light"${LIGHT_LABEL(p)?'':' hidden'}>${LIGHT_LABEL(p)}</div></div></div>
    <div class="photo-info"><div class="pi-row"><span class="photo-name">${esc(p.name)}</span>
      <button class="remove-btn" data-path="${path}" title="Remove from the TOP photos (does not delete the file)">✕ Remove</button></div>
      ${currentStep==='rank'?`<div class="photo-score">${p.score}</div>`:''}</div></div>`;}
const NOT_SHOWN=()=>`No photo here has the label ${[...finishFilter].map(kind=>`“${SUGGESTED[kind].label}”`).join(' or ')}. `
  +`Switch the filter${finishFilter.size>1?'s':''} off to see all photos.`;
let rankView=[];                           // the photos of the TOP N that are shown
function renderRank(items){
  photos=items;rankView=items.filter(isShown);const g=document.getElementById('gallery');
  if(lastStep!==currentStep){g.innerHTML='';lastRankSig='';lastStep=currentStep;}
  const filtered=currentStep==='finish'&&finishFilter.size&&items.length;
  document.getElementById('sShowing').textContent=filtered?`${rankView.length} of ${items.length}`:items.length;
  if(!rankView.length){
    g.innerHTML=EMPTY;lastRankSig='';
    if(filtered||removedCount)g.querySelector('.empty div:last-child').textContent=filtered?NOT_SHOWN()
      :'You removed all of these photos. “Restore all” brings them back.';
    return;}
  const sig=rankView.map(p=>p.rank+':'+p.path+':'+p.score+':'+COVER_LABEL(p)+':'+CROP_LABEL(p)+':'+LIGHT_LABEL(p)+':'+RANK_THUMB(p)).join('|');if(sig===lastRankSig)return;lastRankSig=sig;
  const emp=g.querySelector('.empty');if(emp)emp.remove();
  const existing={};g.querySelectorAll('.photo-card').forEach(n=>existing[n.dataset.path]=n);
  const frag=document.createDocumentFragment();
  rankView.forEach((p,idx)=>{let node=existing[p.path];
    if(node){const rn=node.querySelector('.rank-num');if(rn)rn.textContent=p.rank!=null?p.rank:idx+1;
      const sc=node.querySelector('.photo-score');if(sc)sc.textContent=p.score;
      const cv=node.querySelector('.badge.cover');cv.textContent=COVER_LABEL(p);cv.title=COVER_TITLE(p);cv.hidden=!COVER_LABEL(p);
      const im=node.querySelector('.photo-img');
      [['crop',CROP_LABEL(p)],['light',LIGHT_LABEL(p)]].forEach(([kind,text])=>{
        const b=node.querySelector('.badge.'+kind);b.textContent=text;b.hidden=!text;});
      if(im.getAttribute('src')!==RANK_THUMB(p))im.src=RANK_THUMB(p);
      node.dataset.i=idx;delete existing[p.path];}
    else{const w=document.createElement('div');w.innerHTML=rankCard(p,idx);node=w.firstElementChild;}
    frag.appendChild(node);});
  Object.values(existing).forEach(n=>n.remove());g.appendChild(frag);
}
let ranked=[];                             // the ranking that is shown, if any
function renderRanking(d){
  if(!showsRanking(currentStep))return;    // the user has opened another step since
  ranked=d.photos;setRemoved(d.removed,d.taken_out);renderRank(ranked);
  if(currentStep==='finish')document.getElementById('filterBar').style.display=ranked.length||d.removed?'flex':'none';
  const again=currentStep==='rank'?'Press Start':'Run Rank again',part=d.only_scored;
  document.getElementById('cullChanged').textContent=(part?`⚠️ Only ${part.scored} of ${part.total} photos were scored, so better ones can be missing from this TOP N. ${again} to score the others. `:'')
    +(d.cull_changed?`⚠️ You changed in Cull which photos are kept, so this TOP N can be out of date. ${again} to update it.`:'');
  renderAppear(d.coverage);renderSuggestions(d);showNotApplied();showExportControls();
}
function clearRanking(){
  ranked=rankView=[];setRemoved(0);document.getElementById('cullChanged').textContent='';
  document.getElementById('sShowing').textContent=0;
  renderAppear(null);renderSuggestions({});showNotApplied();showExportControls();}
/* How many improvements there are in the TOP N. For each kind, `d` says whether all were looked
   for, or has null if its suggestions are off. What was accepted counts then too. */
function renderSuggestions(d){
  const inFinish=currentStep==='finish',count=n=>n===1?'1 photo':n+' photos';
  const text=(known,used,open,what,many,done,kept=0)=>[
    open?`${count(open)} with ${what}.`
      :known&&known.complete?(used+kept?`No other suggestions for ${many}.`:`No suggestions for ${many} in these photos.`):'',
    used?`${count(used)} ${done}.`:''].filter(Boolean).join(' ');
  const n=test=>inFinish?ranked.filter(test).length:0;
  const crops=text(d.crop_suggestions,n(p=>p.cropped),n(SUGGESTED.crop.open),'a suggestion for a crop','crops','cropped');
  const light=text(d.brighter_suggestions,n(p=>p.brighter&&p.brighter.accepted),n(SUGGESTED.light.open),'dark faces','brighter versions','brightened',n(p=>p.brighter&&p.brighter.kept));
  const show=(id,icon,t)=>{document.getElementById(id).textContent=inFinish&&t?icon+' '+t:'';return inFinish&&!!t;};
  const any=[show('cropText','✂️',crops),show('lightText','☀️',light),show('notSearched','🔎',d.not_searched)].includes(true);
  document.getElementById('cropLine').hidden=!any;
  showReview();
}
function showReview(){document.getElementById('cropReview').hidden=currentStep!=='finish'||!rankView.some(improvable);}
document.getElementById('cropReview').onclick=()=>{
  lbList=rankView.filter(improvable);if(!lbList.length)return;
  openLb(0,true);(document.querySelector('#lbCompare button')||document.getElementById('lbStage')).focus();};
/* Who appears in the TOP N, and the faces of those who don't. */
let appearSig='';
function renderAppear(c){
  const box=document.getElementById('appear'),sig=JSON.stringify(c||null);
  box.style.display=c?'block':'none';
  if(sig===appearSig)return;
  appearSig=sig;box.replaceChildren();
  if(!c)return;
  const say=(text,cls)=>{const p=document.createElement('p');p.textContent=text;if(cls)p.className=cls;box.appendChild(p);};
  if(!c.applied){say('👥 '+c.message);return;}
  // Those who are missing come first. The label of each face says why it is here.
  const list=[...c.missing,...c.ignored],show=()=>{
    const faces=document.createElement('div');faces.className='faces';
    list.forEach((f,i)=>faces.appendChild(faceButton(list,i,f.reason)).classList.toggle('ignored',i>=c.missing.length));
    if(list.length)box.appendChild(faces);};
  if(!c.people){
    say(`👥 ${c.ignored.length?'You ignore everyone who was recognised':'No people were found'}, so these are the photos with the best scores.`);
    show();return;}
  const people=n=>n===1?'1 person':n+' people';
  const who=c.ignored.length?"you don't ignore":'who was recognised',ignored=c.ignored.length?` You ignore ${people(c.ignored.length)}.`:'';
  if(!c.missing.length)say((c.people===1?`👥 The only person ${who} appears.`:`👥 Everyone ${who} appears: ${people(c.people)}.`)+ignored);
  else say(`👥 ${c.covered} of ${people(c.people)} appear${c.covered===1&&c.people===1?'s':''}.${ignored||' Not covered:'}`);
  show();
  say('People who were not recognised can still be missing.','muted');
}
/* ---- people ---- */
/* A face that opens its photo. `old` can have the button from before, whose image is loaded. */
function faceButton(list,i,label,old){
  const f=list[i];let b=old&&old[f.thumb];
  if(!b){b=document.createElement('button');b.className='face';b.dataset.src=f.thumb;
    const img=document.createElement('img');img.loading='lazy';img.decoding='async';img.alt='';img.src=f.thumb;b.appendChild(img);}
  while(b.children.length>1)b.lastChild.remove();
  if(label){const s=document.createElement('span');s.textContent=label;b.appendChild(s);}
  b.title=f.name;b.setAttribute('aria-label',(label?label+', ':'')+'open '+f.name);
  b.onclick=()=>{lbList=list;openLb(i);};
  return b;
}
/* The button that deletes face data, with what the last one did. The page asks before it does. */
function offerDeletingFaces(said='',focus=false){
  const box=document.getElementById('faceData');
  box.innerHTML=`<button class="btn plain">Delete face data…</button><div class="slider-value" role="status" style="margin-top:6px;overflow-wrap:anywhere">${esc(said)}</div>`;
  const b=box.querySelector('button');b.onclick=askDeletingFaces;if(focus)b.focus();
}
function askDeletingFaces(){
  const box=document.getElementById('faceData');
  if(isRunning||godMode){toast('Stop the current step first.','bad');return;}
  box.innerHTML=`<div class="notice" role="group" aria-labelledby="deleteFacesAsk"><p id="deleteFacesAsk"><b>Delete the face data of all photo folders?</b> This removes where faces are, the descriptions that tell people apart, whom you ignore and the face thumbnails. It can't be undone.</p>
    <p>Your photos, the tiers you set by hand and the crops and brighter versions you accepted stay. People stays installed.</p>
    <div style="display:flex;gap:8px"><button class="btn stopping">Delete</button><button class="btn plain">Cancel</button></div></div>`;
  const [yes,no]=box.querySelectorAll('button');
  no.onclick=()=>offerDeletingFaces('',true);
  box.firstChild.onkeydown=e=>{if(e.key==='Escape'&&!yes.disabled)no.onclick();};
  yes.onclick=()=>{yes.disabled=no.disabled=true;yes.textContent='Deleting…';deleteFaces();};
  no.focus();
}
function deleteFaces(){
  fetch('/api/people/delete',{method:'POST'}).then(r=>r.json().then(d=>({d,refused:r.status===400})))
    .catch(()=>({d:{error:"The face data couldn't be deleted. Is Photo Curator still running?"},refused:true})).then(({d,refused})=>{
      if(!refused){peopleFolder=null;peopleRequest++;}      // also if a part is left, the app no longer shows it
      if(currentStep!=='people'){toast(d.error||'Face data deleted',d.error?'bad':'good');if(!refused&&showsRanking(currentStep))selectAgain();return;}
      if(!refused)activateStep('people');
      offerDeletingFaces(d.error||(d.deleted?'All face data was deleted.':'There was no face data.')
        +(d.damaged.length?` This damaged file was kept and can still contain some. Delete it yourself if you don't need it: ${d.damaged.join(', ')}`:''),true);});
}
function loadPeople(){
  const n=++peopleRequest;
  fetch('/api/people?alike='+alike).then(r=>r.json()).then(d=>{
    if(n!==peopleRequest||currentStep!=='people'||isRunning)return;   // outdated
    if(d.error)toast(d.error,'bad');else renderPeople(d);});
}
// Rows are one line high. Those that don't fit get a button that shows all faces, because
// not every mouse can scroll sideways.
function markLongRows(){
  document.querySelectorAll('.person:not(.open)').forEach(row=>{const f=row.querySelector('.faces');
    row.classList.toggle('long',f.scrollWidth>f.clientWidth);});}
window.addEventListener('resize',markLongRows);
function openRow(row,open){
  row.classList.toggle('open',open);
  const b=row.querySelector('.show-all');b.textContent=open?'Show less':'Show all';b.setAttribute('aria-expanded',open);}
const isIgnored=person=>person.every(f=>f.ignored);
/* The button that ignores a person or undoes it. `box` has their faces and gets dimmed; it
   stays where it is, or the next face would slide under the pointer. `show` says the rest. */
function ignoreButton(box,person,name,show){
  const b=document.createElement('button');let busy=false;b.className='ignore';
  const update=()=>{const on=isIgnored(person);box.classList.toggle('ignored',on);
    b.textContent=on?'Undo':'Ignore';b.setAttribute('aria-label',on?`Undo: ${name} is ignored`:'Ignore '+name);show(on);};
  b.onclick=()=>{
    if(busy)return;
    const ignored=!isIgnored(person);busy=true;
    fetch('/api/people/ignore',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({ignored,faces:person.map(f=>({path:f.path,number:f.number}))})})
      .then(r=>r.json()).then(d=>{
        if(d.error){toast(d.error,'bad');return;}
        box.style.minHeight=box.getBoundingClientRect().height+'px';      // also if what `show` says gets shorter
        person.forEach(f=>{f.ignored=ignored;});update();
        if(box.isConnected)countPeople();
        // Meanwhile the page has asked for something that depends on it.
        else if(showsRanking(currentStep))selectAgain();
        else if(peopleShown)loadPeople();})
      .catch(()=>toast("This couldn't be saved. Is Photo Curator still running?",'bad'))
      .finally(()=>{busy=false;});};
  update();return b;
}
let countPeople=()=>{};   // the numbers in the People view, without those who are ignored
function renderPeople(d){
  const g=document.getElementById('gallery'),old={};
  peopleShown=true;
  // Rows change with the slider, so an open one is recognised by its faces.
  const open=new Set([...g.querySelectorAll('.person.open .face')].map(b=>b.dataset.src));
  document.getElementById('sPeople').textContent=d.people.length;
  if(!d.people.length&&!d.ignored.length&&!d.partly.length&&!d.small.length){
    g.innerHTML='<div class="empty"><div class="icon">👥</div><div>No faces found</div></div>';return;}
  const add=(parent,tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;
    if(text!=null)e.textContent=text;parent.appendChild(e);return e;};
  // Faces that are already on the page move to their new place without loading again.
  g.querySelectorAll('.face').forEach(b=>old[b.dataset.src]=b);
  const all=document.createElement('div');all.className='people';
  const heading=(title,count,text)=>{const n=add(add(all,'h2','',title+' '),'span','',count);add(all,'p','',text);return n;};
  const face=(parent,list,i,label)=>parent.appendChild(faceButton(list,i,label,old));
  const rows=(people,first)=>people.forEach((p,k)=>{
    const name='Person '+(first+k),row=add(all,'div','person'),label=add(row,'div','person-label',name);
    add(label,'span','',p.length+' photos');
    const more=add(label,'button','show-all');more.title='Faces of '+name;
    more.onclick=()=>{openRow(row,!row.classList.contains('open'));markLongRows();};
    const note=document.createElement('span');note.className='note';
    label.append(ignoreButton(row,p,name,on=>{const n=p.filter(f=>f.ignored).length;
      note.textContent=on?'Ignored':n?`${n} of ${p.length} faces ignored`:'';}),note);
    const strip=add(row,'div','faces');p.forEach((_,i)=>face(strip,p,i));
    openRow(row,p.some(f=>open.has(f.thumb)));});
  const singles=(people,first)=>{const box=add(all,'div','faces'),list=people.map(p=>p[0]);
    people.forEach((p,i)=>{
      const name='Person '+(first+i),single=add(box,'div','single'),b=face(single,list,i,name);
      single.appendChild(ignoreButton(single,p,name,on=>faceButton(list,i,on?'Ignored':name,{[p[0].thumb]:b})));});};
  const split=people=>[people.filter(p=>p.length>1),people.filter(p=>p.length===1)];
  const [several,once]=split(d.people),[severalIgnored,onceIgnored]=split(d.ignored),counts=[];
  if(several.length){
    counts.push([heading('In several photos',several.length,'Each row is one person. Select a face to open its photo.'),several,false]);
    rows(several,1);}
  if(once.length){
    counts.push([heading('In one photo',once.length,'Each face is one person who was not recognised in another photo.'),once,false]);
    singles(once,several.length+1);}
  if(d.ignored.length){
    counts.push([heading('Ignored',d.ignored.length,"People Coverage selects no photos for them. Someone counts again when a face that you didn't ignore joins theirs."),d.ignored,true]);
    rows(severalIgnored,d.people.length+1);
    if(onceIgnored.length)singles(onceIgnored,d.people.length+severalIgnored.length+1);}
  countPeople=()=>{
    counts.forEach(([n,people,ignored])=>{n.textContent=people.filter(p=>isIgnored(p)===ignored).length;});
    document.getElementById('sPeople').textContent=[...d.people,...d.ignored].filter(p=>!isIgnored(p)).length;};
  if(d.partly.length){
    heading('Only partly visible',d.partly.length,'Faces at the edge of a photo that are not alike enough to one that is completely visible. They can be of a person above, and the same person can be in here more than once.');
    const box=add(all,'div','faces');d.partly.forEach((_,i)=>face(box,d.partly,i));}
  if(d.small.length){
    heading('Too small to compare',d.small.length,`Faces under ${PEOPLE.smallest} pixels, often in the background. The same person can be in here more than once.`);
    const box=add(all,'div','faces');d.small.forEach((_,i)=>face(box,d.small,i));}
  g.replaceChildren(all);
  markLongRows();
}
/* ---- cull (3-tier, reconciling, filterable) ---- */
let cullView=[], lastCullSig='';
const TIER_NAME={sharp:'Sharp',soft:'Soft',blurry:'Blurry'};
const NEXT_TIER={sharp:'soft',soft:'blurry',blurry:'sharp'};
function cullCardHtml(p,idx){const path=String(p.path).replace(/"/g,'&quot;');
  const cls=p.tier==='sharp'?'kept':p.tier==='soft'?'soft':'rejected';
  return `<div class="photo-card ${cls}" data-i="${idx}" data-path="${path}" data-tier="${p.tier}">
    <button class="badge ${p.badgeType} badge-tier" data-path="${path}" data-tier="${p.tier}" title="Click to change: Sharp → Soft → Blurry">⇄ ${p.badge}</button>
    <img class="photo-img" src="${p.thumb}" loading="lazy" decoding="async">
    <div class="photo-info"><div class="pi-row"><span class="photo-name">${esc(p.name)}</span><span class="ftype${p.raw?'':(p.heic?' heic':' jpg')}">${p.fmt||(p.raw?'RAW':p.heic?'HEIC':'JPG')}</span></div><div class="photo-score">${p.score}</div></div></div>`;}
function renderCullStep(items){
  photos=items;
  // Rebuild the type chips if a new RAW format appeared during the run.
  const fSig=[...new Set(items.filter(p=>p.raw).map(p=>p.fmt||'RAW'))].sort().join(',');
  if(fSig!==lastFmtSig){lastFmtSig=fSig;setupFilterBar();}
  cullView=items.filter(p=>(cullFilter==='all'||p.tier===cullFilter)
    &&(cullType==='all'||(cullType==='raw'?!!p.raw
      :cullType==='heic'?!!p.heic
      :cullType==='jpg'?(!p.raw&&!p.heic)
      :('ext:'+String(p.fmt||'').toLowerCase())===cullType)));
  const g=document.getElementById('gallery');
  if(!cullView.length){g.innerHTML=EMPTY;lastCullSig='';lastStep=currentStep;document.getElementById('sShowing').textContent=0;return;}
  const sig=cullView.map(p=>p.path+':'+p.tier).join('|');
  if(sig===lastCullSig&&lastStep===currentStep)return;
  lastCullSig=sig;lastStep=currentStep;
  const emp=g.querySelector('.empty');if(emp)emp.remove();
  const existing={};g.querySelectorAll('.photo-card').forEach(n=>existing[n.dataset.path]=n);
  const frag=document.createDocumentFragment();
  cullView.forEach((p,idx)=>{let node=existing[p.path];
    if(node&&node.dataset.tier===p.tier){node.dataset.i=idx;delete existing[p.path];}
    else{if(node)node.remove();const w=document.createElement('div');w.innerHTML=cullCardHtml(p,idx);node=w.firstElementChild;}
    frag.appendChild(node);});
  Object.values(existing).forEach(n=>n.remove());g.appendChild(frag);
  document.getElementById('sShowing').textContent=cullView.length;
}
function cullSetTier(path,tier){
  fetch('/api/toggle-status',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({path,tier})}).then(r=>r.json()).then(d=>{
    if(d.error){toast(d.error,'bad');return;}
    document.getElementById('sSharp').textContent=d.sharp;document.getElementById('sSoft').textContent=d.soft;document.getElementById('sBlurry').textContent=d.blurry;
    const pp=photos.find(x=>x.path===path);
    if(pp){pp.tier=d.tier;pp.badge=d.badge;pp.badgeType=d.badgeType;pp.kept=d.kept;pp.rejected=!d.kept;}
    lastCullSig='';renderCullStep(photos);});
}

/* ---- remove / restore (rank and finish) ---- */
function setRemoved(n,inFinish=0){removedCount=n;document.getElementById('removedN').textContent=n;
  document.getElementById('takenOut').textContent=inFinish?` (${inFinish} in Finish, not replaced)`:'';
  document.getElementById('removedBox').style.display=n>0?'block':'none';
  document.getElementById('lbRestore').style.display=(n>0&&showsRanking(currentStep))?'inline-block':'none';}
function removePhoto(path){fetch('/api/exclude',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({path,step:currentStep})}).then(r=>r.json()).then(renderRanking);}
function restoreAll(syncLb){fetch('/api/restore',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({all:true})}).then(r=>r.json()).then(d=>{renderRanking(d);
  if(syncLb&&document.getElementById('lightbox').classList.contains('open'))lbRefresh();});}
document.getElementById('restoreAll').onclick=()=>restoreAll(false);

/* ---- cull status toggle ---- */
function toggleStatus(path,btn,cb){
  fetch('/api/toggle-status',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({path})}).then(r=>r.json()).then(d=>{
    if(d.error){toast(d.error,'bad');return;}
    document.getElementById('sSharp').textContent=d.sharp;document.getElementById('sBlurry').textContent=d.blurry;
    if(cb)cb(d);});
}

/* ---- gallery clicks ---- */
document.getElementById('gallery').addEventListener('click',e=>{
  const rm=e.target.closest('.remove-btn');if(rm){e.stopPropagation();removePhoto(rm.dataset.path);return;}
  const tg=e.target.closest('.status-toggle,.badge-tier');
  if(tg){e.stopPropagation();cullSetTier(tg.dataset.path,NEXT_TIER[tg.dataset.tier||'sharp']);return;}
  const c=e.target.closest('.photo-card');if(!c)return;
  lbList=(currentStep==='cull'?cullView:showsRanking(currentStep)?rankView:photos).slice();
  openLb(parseInt(c.dataset.i));});

/* ---- lightbox ---- */
let lbReview=false;                        // only the photos with improvements, one after the other
let lbSkip=new Set();                      // those whose brightness was decided before the review
let lbPart='crop';                         // which kind is compared, if the photo has both
let lbHad=new Set();                       // those it has had: they stay, whatever is decided
let lbGone=null;                           // the photo removed here, until the user goes on
const lbPhotos=()=>photos.filter(p=>lbHad.has(p.path)||isShown(p)&&(!lbReview||improvable(p)));
/* The kinds of improvements of a photo. That of the filter comes first if only one is on. */
const lbParts=p=>{
  const parts=currentStep==='finish'&&p?[p.crops&&'crop',p.brighter&&'light'].filter(Boolean):[];
  return finishFilter.size===1&&finishFilter.has('light')?parts.reverse():parts;};
const lbAsked=p=>lbParts(p).filter(part=>part!=='light'||!lbReview||!lbSkip.has(p.path));
function openLb(i,review=false){lbReview=review;lbIndex=i;lightShown={};lbGone=null;
  lbSkip=new Set(photos.filter(p=>p.brighter&&p.brighter.kept).map(p=>p.path));
  lbHad=new Set(lbList.map(p=>p.path));lbPart=lbAsked(lbList[i])[0]||'crop';
  showLb();document.getElementById('lightbox').classList.add('open');}
/* The next or previous photo. A review asks about both kinds before it goes on. */
function lbMove(by){
  lbGone=null;
  const at=lbAsked(lbList[lbIndex]),other=at.includes(lbPart)&&at[at.indexOf(lbPart)+by];
  if(lbReview&&other)lbPart=other;
  else{
    lbIndex=(lbIndex+by+lbList.length)%lbList.length;
    const parts=lbAsked(lbList[lbIndex]);
    lbPart=(lbReview&&by<0?parts[parts.length-1]:parts[0])||'crop';}
  showLb();
}
/* Opening it again also loads pictures again that couldn't be loaded. */
function closeLb(){
  holdLight(false);lbStage.dataset.key=document.getElementById('lbCompare').dataset.key='';
  showWhole('');dropAhead([]);
  document.getElementById('lightbox').classList.remove('open');}
/* After photos were removed or restored. Shows the photo that was just removed if it is back, or
   else the same one, or the next one that is left. Others can be new in the list, also in front
   of it. Another photo begins with the first part, as in lbMove(). */
function lbRefresh(){
  const before=lbList[lbIndex],wanted=[lbGone,...lbList.slice(lbIndex).map(p=>p.path)];
  lbList=lbPhotos();lbList.forEach(p=>lbHad.add(p.path));
  if(!lbList.length){closeLb();return;}
  const found=wanted.map(path=>lbList.findIndex(p=>p.path===path)).find(i=>i>=0);
  lbIndex=found===undefined?lbList.length-1:found;
  const p=lbList[lbIndex];
  if(!before||p.path!==before.path)lbPart=lbAsked(p)[0]||'crop';
  showLb();
}
const CATINFO={aesthetic:'Overall "magazine appeal" — a transparent blend of composition, color, sharpness, dynamic range and exposure.',
  composition:'Subject placement, horizon leveling and visual balance.',technical:'Exposure, dynamic range, tonal spread, white balance and noise.',
  sharpness:'Contrast-normalized focus. High = crisp; haze does NOT count as blur.',color:'Vividness plus how well the hues relate.'};
const SUBINFO={'Rule of thirds':'Closeness of the main subject to a rule-of-thirds / golden-ratio point.','Horizon level':'How level the dominant straight line is (100=straight, ~60=no clear horizon).',
  'Balance':'Even spread of visual weight left vs right.','Exposure':'Freedom from clipped blacks/whites.','Dynamic range':'Spread between deepest shadow and brightest highlight.',
  'Tonal range':'How richly tones fill the histogram (entropy).','White balance':'Neutrality of color cast (artistic warm/cool lowers it).','Noise (clean)':'Cleanliness in flat areas (high=clean).',
  'Colorfulness':'Saturation & color variety.','Color harmony':'How well dominant hues relate (analogous/complementary).'};
const GROUPS=[['composition','Composition',['Rule of thirds','Horizon level','Balance']],
  ['technical','Technical',['Exposure','Dynamic range','Tonal range','White balance','Noise (clean)']],['color','Color',['Colorfulness','Color harmony']]];
function barColor(v){return v>=70?'#22c55e':v>=45?'#f59e0b':'#ef4444';}
function barRow(label,v,info,cat,color){const t=(info||'').replace(/"/g,'&quot;');
  const fillBg=color?color:barColor(v);
  const labStyle=color?` style="color:${color};font-weight:600;border-left:3px solid ${color};padding-left:6px"`:'';
  return `<div class="bar${cat?' cat':''}" title="${label}: ${t}"><span class="lab"${labStyle}>${label}</span><span class="track"><span class="fill" style="width:${v}%;background:${fillBg}"></span></span><span class="num">${v}</span></div>`;}
function showLb(){
  const p=lbList[lbIndex];if(!p)return;
  showPhoto(p);
  document.getElementById('lbName').textContent=(p.rank!=null?'#'+p.rank+'  ':'')+p.name;
  const extra=(currentStep==='dedup')
    ? ((p.group>1)?('   ·   Best of '+p.group+' ('+(p.group-1)+' set aside)'):'   ·   Original')
    : (p.score!=null&&currentStep!=='finish'?'   ·   '+p.score:'');
  document.getElementById('lbCount').textContent=(lbIndex+1)+' / '+lbList.length+extra;
  const rm=document.getElementById('lbRemove'),rs=document.getElementById('lbRestore'),tg=document.getElementById('lbToggle');
  rm.style.display=(showsRanking(currentStep)&&p.rank!=null)?'inline-block':'none';
  rs.style.display=(showsRanking(currentStep)&&removedCount>0)?'inline-block':'none';
  tg.style.display=currentStep==='cull'?'inline-block':'none';
  if(currentStep==='cull')tg.textContent='⇄ '+(TIER_NAME[p.tier]||'Sharp')+' → '+(TIER_NAME[NEXT_TIER[p.tier||'sharp']]);
  const side=document.getElementById('lbSide');
  if(currentStep==='rank'&&p.scores){
    const metrics=CATS.map(([k,lab])=>({label:lab,value:(p.scores&&p.scores[k])||0}));
    let html=`<div style="text-align:center">${radarSVG(metrics,150)}</div><h3>Category scores</h3>`;
    CATS.forEach(([k,lab],ci)=>html+=barRow(lab,(p.scores&&p.scores[k])||0,CATINFO[k],true,CATCOLORS[ci]));
    const d=p.detail||{};GROUPS.forEach(([k,lab,keys])=>{const cv=(p.scores&&p.scores[k]);html+=`<h3>${lab}<span>${cv!=null?cv:''}</span></h3>`;keys.forEach(key=>{if(key in d)html+=barRow(key,d[key],SUBINFO[key]);});});
    html+=`<div style="font-size:10px;opacity:.5;margin-top:14px">Hover any row for what it measures.</div>`;
    side.style.display='block';side.innerHTML=html;
  }else{side.style.display='block';side.innerHTML=`<h3>${currentStep==='cull'?'Sharpness':'Photo'}</h3><div style="font-size:13px;opacity:.85">${esc(p.name)}</div><div style="font-size:26px;font-weight:700;margin-top:8px">${p.score!=null&&currentStep!=='finish'?p.score:''}</div>`;}
  loadExif(p.path,side);
}
/* The photo, or a comparison: the whole photo next to its crops, or the photo and its brighter
   versions in the same place. The choices stay the same elements while only what is used
   changes, so that nothing moves and the keyboard keeps its place. */
let choiceSaving=false;
const cropChoices=p=>[{image:p.whole,title:'Whole photo',label:'Keep whole photo',alt:'The whole photo',used:!p.cropped,kind:null},
  ...p.crops.map(c=>({kind:c.kind,image:c.image,used:c.accepted,title:c.zoom>1?c.zoom+'× closer':c.zoom?'Vertical':'Your crop',
    label:c.kind==='vertical'?'Use vertical crop':'Use this crop',alt:c.kind==='vertical'?'Vertical crop':'Crop'}))]
  .map(c=>({...c,use:()=>useChoice('/api/crop',{path:p.path,kind:c.kind})}));
/* A download can be cut off, for example in a remote session. Another address then keeps the
   browser from using the broken picture again. */
function loadPicture(im,url,done,tries=0){
  im.onload=()=>done(im);
  im.onerror=()=>{
    if(tries<3)setTimeout(()=>{if(im.isConnected)loadPicture(im,url,done,tries+1);},300*(tries+1));
    else{const s=document.createElement('span');s.textContent="This picture couldn't be loaded. Close this view and open it again.";
      s.className=im.className;s.dataset.kind=im.dataset.kind||'';im.replaceWith(s);done(null);}};
  im.src=url+(tries?'&again='+Date.now():'');
}
/* Without its address, the browser stops loading a picture that nobody will see. */
function stopPicture(im){im.onload=im.onerror=null;im.removeAttribute('src');}
/* The whole photo, on its own. */
const lbWhole=document.getElementById('lbWhole');
const wholeImage=p=>'/api/image?path='+encodeURIComponent(p.path);
function showWhole(url,name){
  if(lbWhole.dataset.url===url)return;
  lbWhole.querySelectorAll('img').forEach(stopPicture);
  lbWhole.dataset.url=url;lbWhole.classList.toggle('loading',!!url);lbWhole.replaceChildren();
  if(!url)return;
  const im=document.createElement('img');im.className='lb-img';im.alt=name;lbWhole.append(im);
  loadPicture(im,url,()=>{
    if(lbWhole.dataset.url!==url)return;
    lbWhole.classList.remove('loading');loadAhead();});
}
/* The pictures of the next and the previous photo are loaded once those of this one are there.
   The page holds on to them, so that the browser shows them without asking for them again. */
let lbAhead=[];
const picturesOf=p=>{
  const parts=lbParts(p);
  return parts.length?parts.flatMap(part=>(part==='light'?lightVersions(p):cropChoices(p)).map(c=>c.image)):[wholeImage(p)];};
const picturesNear=()=>[0,1,lbList.length-1].flatMap(by=>picturesOf(lbList[(lbIndex+by)%lbList.length]));
function dropAhead(wanted){
  lbAhead.filter(im=>!wanted.includes(im.dataset.url)).forEach(stopPicture);
  lbAhead=lbAhead.filter(im=>wanted.includes(im.dataset.url));
}
function loadAhead(){
  const lb=document.getElementById('lightbox');
  if(!lb.classList.contains('open')
    ||![...lb.querySelectorAll('#lbWhole img,#lbCompare img,#lbStage img')].every(im=>im.complete))return;
  new Set(picturesNear()).forEach(url=>{
    if(lbAhead.some(im=>im.dataset.url===url))return;
    const im=new Image();im.dataset.url=url;im.src=url;lbAhead.push(im);});
}
/* The brightness. Selecting a version only shows it: using it takes another button. */
let lightShown={};                         // {path, kind} of the version in the large picture
let lightHeld=false;                       // shows the photo as it is, until the user lets go
const LIGHT_TITLE={before:'As it is',little:'A little brighter',full:'Brighter',accepted:'Your brighter version'};
const lightVersions=p=>[{kind:'before',image:p.brighter.before,accepted:!p.brighter.accepted},...p.brighter.versions];
const lbStage=document.getElementById('lbStage'),lbLight=document.getElementById('lbLight'),
  lbUse=document.getElementById('lbUse'),lbKeep=document.getElementById('lbKeep');
function showLight(p){
  const those=lightVersions(p),strip=document.getElementById('lbVersions'),key=those.map(v=>v.image).join('|');
  if(lightShown.path!==p.path||!those.some(v=>v.kind===lightShown.kind))
    lightShown={path:p.path,kind:p.brighter.accepted?those.find(v=>v.accepted).kind:p.brighter.kept?'before':'full'};
  if(lbStage.dataset.key!==key){
    const focused=strip.contains(document.activeElement);
    lbStage.dataset.key=key;lbStage.classList.add('loading');
    lbStage.replaceChildren(...those.map(v=>{const im=document.createElement('img');im.alt='';im.dataset.kind=v.kind;return im;}));
    strip.replaceChildren(...those.map(v=>{
      const b=document.createElement('button');b.dataset.kind=v.kind;
      b.innerHTML=`<img alt=""><span>${LIGHT_TITLE[v.kind]}</span><span class="used-text"></span>`;
      b.onclick=()=>{lightShown.kind=v.kind;renderLight();};
      return b;}));
    /* All of them before the first one is shown, so that nothing flickers. */
    let open=those.length;
    [...lbStage.children].forEach((im,i)=>loadPicture(im,those[i].image,loaded=>{
      if(lbStage.dataset.key!==key)return;
      if(loaded)strip.children[i].querySelector('img').src=loaded.src;
      if(!--open){lbStage.classList.remove('loading');loadAhead();}}));
    if(focused)lbStage.focus();
  }
  renderLight();
}
function renderLight(){
  const p=lbList[lbIndex];if(lbLight.hidden||!p||!p.brighter)return;
  const those=lightVersions(p),shown=those.find(v=>v.kind===lightShown.kind),now=lightHeld?those[0]:shown;
  if(!shown)return;
  const say=LIGHT_TITLE[now.kind]+(now.accepted?' · In use':' · Not in use');
  [...lbStage.children].forEach(c=>c.classList.toggle('on',c.dataset.kind===now.kind));
  lbStage.setAttribute('aria-label',LIGHT_TITLE[now.kind]+(shown===those[0]?'':'. Hold the space bar to see the photo as it is'));
  document.getElementById('lbShown').textContent=say;
  document.querySelectorAll('#lbVersions button').forEach(b=>{
    const v=those.find(v=>v.kind===b.dataset.kind);
    b.setAttribute('aria-pressed',v===shown);b.querySelector('.used-text').textContent=v.accepted?'✓ In use':'';});
  if(shown===those[0]&&document.activeElement===lbUse)lbStage.focus();
  lbUse.style.visibility=shown===those[0]?'hidden':'';
  lbUse.textContent=shown.accepted?'✓ In use':`Use “${LIGHT_TITLE[shown.kind]}”`;lbUse.classList.toggle('done',shown.accepted);
  lbKeep.textContent=p.brighter.kept?'✓ Kept as it is':'Keep as it is';lbKeep.classList.toggle('done',p.brighter.kept);
  document.getElementById('lbHold').textContent=shown===those[0]?'':'Hold the picture or the space bar to see the photo as it is';
}
function decideLight(kind){
  const p=lbList[lbIndex];
  useChoice('/api/brighter',{path:p.path,kind},()=>{if(lightShown.path===p.path)lightShown.kind=kind||'before';});}
lbUse.onclick=()=>{if(!lbUse.classList.contains('done'))decideLight(lightShown.kind);};
lbKeep.onclick=()=>{if(!lbKeep.classList.contains('done'))decideLight(null);};
function holdLight(on){if(lightHeld!==on){lightHeld=on;renderLight();}}
lbStage.addEventListener('pointerdown',e=>{if(e.button)return;lbStage.setPointerCapture(e.pointerId);holdLight(true);});
['pointerup','pointercancel','lostpointercapture'].forEach(t=>lbStage.addEventListener(t,()=>holdLight(false)));
lbStage.addEventListener('contextmenu',e=>{if(lightHeld)e.preventDefault();});       // a long touch
window.addEventListener('blur',()=>holdLight(false));
document.addEventListener('keyup',e=>{if(e.key===' ')holdLight(false);});
document.addEventListener('keydown',e=>{
  if(e.key!==' '||lbLight.hidden||!document.getElementById('lightbox').classList.contains('open')
    ||document.activeElement.closest('button,input,select'))return;
  e.preventDefault();holdLight(true);});
/* After a click, the space bar belongs to the picture and not to the button. */
document.getElementById('lightbox').addEventListener('click',e=>{
  if(e.detail&&!lbLight.hidden&&e.target.closest('button'))lbStage.focus();});
function showPhoto(p){
  const box=document.getElementById('lbCompare');
  const parts=lbParts(p),bar=document.getElementById('lbParts');
  dropAhead(picturesNear());
  let focused=[...box.querySelectorAll('button')].indexOf(document.activeElement);
  const inLight=lbLight.contains(document.activeElement);
  if(inLight)focused=0;
  if(!parts.includes(lbPart))lbPart=parts[0]||'crop';
  if(parts.length<2&&bar.contains(document.activeElement))focused=0;       // the switch goes away
  bar.hidden=parts.length<2;
  bar.querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',b.dataset.part===lbPart));
  const one=parts.length>0&&lbPart==='light';
  document.getElementById('lightbox').classList.toggle('comparing',parts.length>0);
  document.getElementById('lightbox').classList.toggle('one',one);
  box.hidden=!parts.length||one;lbLight.hidden=!one;
  showWhole(parts.length?'':wholeImage(p),p.name);
  if(!parts.length){
    box.replaceChildren();box.dataset.key='';
    if(focused>=0)document.getElementById('lbNext').focus();
    return;}
  if(one){
    box.replaceChildren();box.dataset.key='';showLight(p);
    if(focused>=0&&!inLight)lbStage.focus();
    return;}
  const choices=cropChoices(p);
  const key=choices.map(c=>c.image).join('|');
  if(box.dataset.key!==key){
    box.dataset.key=key;box.scrollTop=0;
    box.replaceChildren(...choices.map(c=>{
      const f=document.createElement('figure');f.className='lb-choice';
      f.innerHTML=`<span class="closer">${c.title}</span><img alt="${c.alt}"><button>${c.label}</button><span class="used-text"></span>`;
      loadPicture(f.querySelector('img'),c.image,im=>{if(im)f.style.flexGrow=im.naturalWidth/im.naturalHeight;loadAhead();});
      return f;}));
    if(focused>=0)box.querySelectorAll('button')[Math.min(focused,choices.length-1)].focus();
  }
  choices.forEach((c,i)=>{const f=box.children[i],b=f.querySelector('button');
    f.classList.toggle('used',c.used);b.setAttribute('aria-pressed',c.used);
    f.querySelector('.used-text').textContent=c.used?'✓ In use':'';
    b.onclick=()=>{if(!c.used)c.use();};});
}
function useChoice(address,what,saved){
  if(choiceSaving)return;
  choiceSaving=true;
  fetch(address,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(what)})
    .then(r=>r.json()).catch(()=>({error:"This couldn't be saved. Is Photo Curator still running?"})).then(d=>{
      choiceSaving=false;
      if(d.error){toast(d.error,'bad');return;}
      if(!showsRanking(currentStep))return;
      if(saved)saved();
      renderRanking(d);
      const now=Object.fromEntries(photos.map(p=>[p.path,p]));
      lbList=lbList.map(p=>now[p.path]||p);
      if(document.getElementById('lightbox').classList.contains('open'))showLb();});
}
/* val is HTML: pass anything read from the photo through esc() first */
function exifRow(label,val){return `<div class="exrow"><span class="lab">${label}</span><span class="val">${val}</span></div>`;}
function loadExif(path,side){
  const token=path;side.dataset.exifToken=token;
  fetch('/api/exif?path='+encodeURIComponent(path)).then(r=>r.json()).then(e=>{
    if(side.dataset.exifToken!==token)return; // user moved on
    let rows='';
    if(e.date)rows+=exifRow('Date',esc(e.date));
    if(e.time)rows+=exifRow('Time',esc(e.time.split('+')[0]));
    if(e.camera)rows+=exifRow('Camera',esc(e.camera));
    if(e.lens)rows+=exifRow('Lens',esc(e.lens));
    const settings=[e.focal,e.aperture,e.shutter,e.iso].filter(Boolean)
      .map(s=>`<span style="white-space:nowrap">${esc(s)}</span>`).join(' · ');
    if(settings)rows+=exifRow('Settings',settings);
    if(e.lat!=null&&e.lon!=null)
      rows+=exifRow('Location',`<span style="white-space:nowrap">${e.lat.toFixed(5)}, ${e.lon.toFixed(5)}</span>`);
    if(!rows)rows=`<div style="font-size:12px;opacity:.5">No EXIF metadata.</div>`;
    side.insertAdjacentHTML('beforeend',`<h3>Details</h3>${rows}`);
  }).catch(()=>{});
}

document.getElementById('lbClose').onclick=closeLb;
document.getElementById('lightbox').addEventListener('click',e=>{if(e.target.id==='lightbox')closeLb();});
document.getElementById('lbPrev').onclick=()=>lbMove(-1);
document.getElementById('lbNext').onclick=()=>lbMove(1);
document.querySelectorAll('#lbParts button').forEach(b=>b.onclick=()=>{lbPart=b.dataset.part;showLb();});
function lbRemoveCurrent(){const p=lbList[lbIndex];if(!p||p.rank==null)return;   // not in the selection
  lbGone=lbGone||p.path;
  fetch('/api/exclude',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({path:p.path,step:currentStep})}).then(r=>r.json()).then(d=>{
    renderRanking(d);lbRefresh();});}
document.getElementById('lbRemove').onclick=lbRemoveCurrent;
document.getElementById('lbRestore').onclick=()=>restoreAll(true);
document.getElementById('lbToggle').onclick=()=>{const p=lbList[lbIndex];if(!p)return;
  const next=NEXT_TIER[p.tier||'sharp'];
  fetch('/api/toggle-status',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({path:p.path,tier:next})}).then(r=>r.json()).then(d=>{
    if(d.error){toast(d.error,'bad');return;}
    document.getElementById('sSharp').textContent=d.sharp;document.getElementById('sSoft').textContent=d.soft;document.getElementById('sBlurry').textContent=d.blurry;
    const pp=photos.find(x=>x.path===p.path);
    if(pp){pp.tier=d.tier;pp.badge=d.badge;pp.badgeType=d.badgeType;pp.kept=d.kept;pp.rejected=!d.kept;}
    p.tier=d.tier;
    lastCullSig='';renderCullStep(photos);showLb();});};
document.addEventListener('keydown',e=>{
  if(!document.getElementById('lightbox').classList.contains('open'))return;
  if(e.key==='Escape')closeLb();
  if(e.key==='ArrowLeft')document.getElementById('lbPrev').click();
  if(e.key==='ArrowRight')document.getElementById('lbNext').click();
  if(showsRanking(currentStep)&&(e.key==='x'||e.key==='X'||e.key==='Delete'||e.key==='Backspace')){e.preventDefault();lbRemoveCurrent();}});

/* export: runs in the background on the server, next to any other step */
const PROFILES={{ profiles|tojson }};
const exportBtn=document.getElementById('exportBtn'), exportProfile=document.getElementById('exportProfile'),
  exportOutput=document.getElementById('exportOutput');
const DOWNLOADS={{ downloads|tojson }};
let exporting=false;
exportOutput.placeholder=DOWNLOADS;
/* Without a chosen folder, the app makes one in the downloads. It has the date by then. */
function showExportFolder(){
  const d=new Date(),day=[d.getFullYear(),d.getMonth()+1,d.getDate()].map(n=>String(n).padStart(2,'0')).join('-');
  document.getElementById('exportWhere').innerHTML=exportOutput.value.trim()?'Each export gets a new folder in here. Leave this empty for '+esc(DOWNLOADS)+'.'
    :`Goes to a new folder in ${esc(DOWNLOADS)}:<br>${day}_Photo_Curator_Photos`;
}
exportOutput.oninput=showExportFolder;
function remembered(key){try{return localStorage.getItem(key)||'';}catch(e){return '';}}
function remember(key,value){try{localStorage.setItem(key,value);}catch(e){}}
function showProfile(){
  const p=PROFILES.find(p=>p.id===exportProfile.value);
  document.getElementById('exportDescription').textContent=p.description;
  document.getElementById('exportWarning').textContent=p.warning?'⚠️ '+p.warning:'';
  showNotApplied();
}
function showNotApplied(){
  const n=ranked.filter(p=>p.cropped).length,light=ranked.filter(p=>p.brighter&&p.brighter.accepted).length;
  const copies=PROFILES.find(p=>p.id===exportProfile.value).kind==='copy';
  document.getElementById('exportCrops').textContent=n&&copies
    ?`✂️ Crops don't apply to original files. ${n===1?'1 photo that you cropped is':n+' photos that you cropped are'} copied whole.`:'';
  document.getElementById('exportLight').textContent=light&&copies
    ?`☀️ Original files are not brightened. ${light===1?'1 photo that you brightened is':light+' photos that you brightened are'} copied as ${light===1?'it is':'they are'}.`:'';
}
exportProfile.innerHTML=PROFILES.map(p=>`<option value="${esc(p.id)}">${esc(p.name)}</option>`).join('');
if(PROFILES.some(p=>p.id===remembered('exportProfile')))exportProfile.value=remembered('exportProfile');
exportOutput.value=remembered('exportOutput');
exportProfile.onchange=showProfile;showProfile();
/* They belong to Finish, and the button needs photos too. While an export runs, its progress and
   the button that stops it are in every step. */
function showExportControls(){
  const n=currentStep==='finish'?ranked.length:0;
  showExportFolder();
  document.getElementById('exportPanel').style.display=currentStep==='finish'?'block':'none';
  document.getElementById('exportProgress').style.display=exporting?'block':'none';
  exportBtn.style.display=(n||exporting)?'block':'none';
  exportBtn.classList.toggle('stopping',exporting);
  exportBtn.textContent=exporting?'■ Stop export':`⬇ Export ${n} photo${n===1?'':'s'}`;
}
showExportControls();
document.getElementById('exportBrowse').onclick=()=>fetch('/api/browse-output',{method:'POST'}).then(r=>r.json())
  .then(d=>{if(d.folder){exportOutput.value=d.folder;showExportFolder();}});
exportBtn.onclick=()=>{
  if(exporting){exportBtn.disabled=true;exportBtn.textContent='Stopping…';
    fetch('/api/stop/export',{method:'POST'});return;}
  const profile=exportProfile.value, output=exportOutput.value.trim();
  exportBtn.disabled=true;
  // First what was changed just now, so that the export has the photos on the page.
  (weightTimer?selectAgain():selecting.then(ok=>ok||selectAgain())).then(ok=>ok?fetch('/api/export',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({profile,output,...(optionsSent?{topn}:{})})}).then(r=>r.json()):null)   // else that of the app
    .catch(()=>({error:"The export couldn't be started. Is Photo Curator still running?"})).then(d=>{
      exportBtn.disabled=false;
      if(!d)return;                        // the reason was already shown
      if(d.missing&&output){               // renamed, deleted or unplugged since, or mistyped
        const old=output===remembered('exportOutput');
        if(old){exportOutput.value='';showExportFolder();}
        toast(d.error+(old?`. Press Export again to use ${DOWNLOADS}, or choose another folder.`
          :`. Choose another one, or leave it empty for ${DOWNLOADS}.`),'bad');return;}
      if(d.error){toast(d.error,'bad');return;}
      remember('exportProfile',profile);remember('exportOutput',output);
      followExport();});
};
function followExport(){
  exporting=true;showExportControls();
  document.getElementById('exportResult').innerHTML='';
  pollExport();
}
function pollExport(){
  fetch('/api/progress/export').then(r=>r.json()).then(d=>{
    document.getElementById('exportFill').style.width=d.progress+'%';
    document.getElementById('exportStatus').textContent=d.status;
    if(d.running){setTimeout(pollExport,300);return;}
    exporting=false;exportBtn.disabled=false;showExportControls();
    showExportResult(d.result);
    toast(d.status,d.result&&!d.result.failed.length?'good':'bad');});
}
function showExportResult(r){
  const list=(title,items,text)=>items.length?`<div style="margin-top:8px"><b>${title}</b></div><ul>`
    +items.map(i=>`<li>${esc(i.name)}: ${esc(i[text])}</li>`).join('')+'</ul>':'';
  document.getElementById('exportResult').innerHTML=r?((r.folder?`<div style="margin-top:6px">Saved in ${esc(r.folder)}</div>`:'')
    +list('Not exported',r.failed,'reason')+list('Good to know',r.notes,'note')):'';
}
/* An export goes on when the page is reloaded. */
fetch('/api/progress/export').then(r=>r.json()).then(d=>{if(d.running)followExport();});
</script></body></html>'''


# --------------------------------------------------------------------------- #
#  Routes
# --------------------------------------------------------------------------- #
@app.route('/')
def index():
    entry = faces.CURRENT
    return render_template_string(
        HTML, profiles=[asdict(p) for p in PROFILES.values()],
        downloads=export.downloads_folder().name,
        people={'alike': entry.alike, 'min': entry.alike_range[0], 'max': entry.alike_range[1],
                'smallest': entry.smallest})


@app.route('/api/shortcuts')
def api_shortcuts():
    return jsonify({'sd': detect_sd_cards(), 'recent': load_recents(),
                    'rawpy': HAS_RAWPY, 'heif': HAS_HEIF})


@app.route('/api/browse', methods=['POST'])
def api_browse():
    folder = native_folder_dialog("Select your photo folder")
    if folder and Path(folder).is_dir():
        problem = folder_problem(folder)
        if problem:
            return jsonify({'folder': None, 'error': problem})
        state['folder'] = folder
        save_recent(folder)
        return jsonify({'folder': folder})
    return jsonify({'folder': None})


@app.route('/api/browse-output', methods=['POST'])
def api_browse_output():
    """Pick the folder that exports go to. Never becomes the photo folder."""
    return jsonify({'folder': native_folder_dialog("Select where to put your exports",
                                                   allow_new=True)})


@app.route('/api/thumb')
def api_thumb():
    p = _safe_image_path(request.args.get('path', ''))
    if not p:
        abort(404)
    f = make_thumb_file(str(p))
    if not f:
        abort(404)
    resp = send_file(str(f))
    resp.headers['Cache-Control'] = 'public, max-age=86400'
    return resp


# The longest side of the large view, in pixels. An original can have 20 MB or more, which takes
# too long when the page is open on another computer, or the photos are on a slow card.
VIEW_SIZE = 2560


def _view_file(image_path):
    """A JPEG of a photo for the large view, in any format that the app reads, or None.
    Cached on disk like thumbnails, keyed by path+mtime."""
    try:
        mtime = os.path.getmtime(image_path)
        key = hashlib.md5(f"{image_path}:{mtime}:view-v1:{VIEW_SIZE}".encode()).hexdigest()
        out = paths.cache_folder() / f"{key}_view.jpg"
        if not out.exists():
            _write_whole(out, lambda part: write_preview(image_path, part, None, VIEW_SIZE))
        return out
    except Exception as e:           # each image library raises its own kinds
        logger.warning(f"view fail {image_path}: {e}")
        return None


@app.route('/api/image')
def api_image():
    p = _safe_image_path(request.args.get('path', ''))
    if not p:
        abort(404)
    f = _view_file(str(p))
    if not f:
        if needs_jpeg_preview(p):
            abort(404)
        f = p                        # a browser can often still show a part of a damaged photo
    return send_file(str(f))         # the browser asks each time if the photo has changed


@app.route('/api/face')
def api_face():
    path, number = request.args.get('path', ''), request.args.get('number', type=int)
    if number is None or not _safe_image_path(path):
        abort(404)
    f = face_file(path, number)
    if not f:
        abort(404)
    resp = send_file(str(f))
    resp.headers['Cache-Control'] = 'no-store'     # deleting face data can't reach the browser
    return resp


def _ratio(v):
    try:
        return float(v)
    except Exception:
        try:
            return v.numerator / v.denominator
        except Exception:
            return None


def _gps_to_deg(val, ref):
    try:
        d = _ratio(val[0]); m = _ratio(val[1]); s = _ratio(val[2])
        deg = d + m / 60.0 + s / 3600.0
        if ref in ('S', 'W'):
            deg = -deg
        return round(deg, 6)
    except Exception:
        return None


def extract_exif(path):
    """Pull human-friendly capture details from a photo's EXIF."""
    from PIL.ExifTags import TAGS, GPSTAGS
    out = {}
    try:
        # RAW-aware: for RAW files this reads the embedded JPEG preview,
        # which carries the camera's full EXIF block.
        with open_image_pil(path) as img:
            exif = img.getexif()
            if not exif:
                return out
            tags = {TAGS.get(k, k): v for k, v in exif.items()}
            # Capture time, lens and shooting settings live in the Exif sub-IFD
            try:
                sub = exif.get_ifd(0x8769)
                subtags = {TAGS.get(k, k): v for k, v in sub.items()}
            except Exception:
                subtags = {}
            # Date / time. DateTime is when the file was last changed, so it's
            # only the fallback.
            dt = subtags.get('DateTimeOriginal') or tags.get('DateTime')
            if isinstance(dt, str) and ' ' in dt:
                d, t = dt.split(' ', 1)
                out['date'] = d.replace(':', '-')
                out['time'] = t
            # Camera / lens
            make = (tags.get('Make') or '').strip()
            model = (tags.get('Model') or '').strip()
            if make or model:
                out['camera'] = (make + ' ' + model).strip() if model and not model.startswith(make) else (model or make)
            lens = subtags.get('LensModel')
            if lens:
                out['lens'] = str(lens).strip()
            # Shooting settings
            fnum = _ratio(subtags.get('FNumber'))
            if fnum:
                out['aperture'] = 'f/' + (str(int(fnum)) if fnum == int(fnum) else str(round(fnum, 1)))
            exp = subtags.get('ExposureTime')
            if exp is not None:
                er = _ratio(exp)
                if er and er < 1:
                    out['shutter'] = '1/' + str(int(round(1 / er))) + 's'
                elif er:
                    out['shutter'] = str(round(er, 1)) + 's'
            iso = subtags.get('ISOSpeedRatings') or subtags.get('PhotographicSensitivity')
            if iso:
                out['iso'] = 'ISO ' + str(iso if not isinstance(iso, (list, tuple)) else iso[0])
            fl = _ratio(subtags.get('FocalLength'))
            if fl:
                out['focal'] = str(int(round(fl))) + 'mm'
            # GPS
            try:
                gps = exif.get_ifd(0x8825)
            except Exception:
                gps = None
            if gps:
                g = {GPSTAGS.get(k, k): v for k, v in gps.items()}
                lat = _gps_to_deg(g.get('GPSLatitude'), g.get('GPSLatitudeRef'))
                lon = _gps_to_deg(g.get('GPSLongitude'), g.get('GPSLongitudeRef'))
                if lat is not None and lon is not None:
                    out['lat'] = lat; out['lon'] = lon
    except OSError as e:             # missing, or not a photo: Pillow's error for that is one too
        logger.warning(f"reading the details failed {path}: {e}")
    except Exception as e:           # each image library raises its own kinds
        logger.warning(f"reading the details failed {path}: {e}", exc_info=True)
    return out


@app.route('/api/exif')
def api_exif():
    p = _safe_image_path(request.args.get('path', ''))
    if not p:
        abort(404)
    return jsonify(extract_exif(str(p)))


@app.route('/api/dates', methods=['POST'])
def api_dates():
    """Start reading when the photos in a folder were taken. Stops doing it for another one."""
    folder = (request.get_json() or {}).get('folder')
    if not isinstance(folder, str) or not folder:
        return jsonify({'error': 'Say which folder'}), 400
    problem = folder_problem(folder)
    if problem:
        return jsonify({'error': problem}), 400
    with _dates_lock:
        state['dates']['cancel'] = True
        state['dates'] = s = {**_no_dates(folder), 'running': True}
    threading.Thread(target=run_dates, args=(s, folder), daemon=True).start()
    return jsonify({'ok': True})


@app.route('/api/ranges')
def api_ranges():
    """For the page: for each step after Cull, the range of dates that its results for this
    folder are from, if it has any, and the range that it would use now, with the step that this
    one is from. None is the selected one, which only the page knows."""
    folder = request.args.get('folder', '')
    has_results = {'dedup': _is_complete('dedup', folder),
                   'rank': bool(folder) and ranked_folder() == folder,
                   'people': bool(state['people']['found'])
                   and state['people']['src_folder'] == folder}

    def about(step):
        source = range_from(step, folder)
        return {'used': state[step]['range'] if has_results[step] else None,
                'next': state[source]['range'] if source else None, 'from': source}
    return jsonify({step: about(step) for step in has_results})


@app.route('/api/run/<step>', methods=['POST'])
def api_run(step):
    data = request.get_json() or {}
    folder = data.get('folder', '')
    problem = folder_problem(folder)
    if problem:
        return jsonify({'error': problem}), 400
    try:
        open_store().close()        # only now: this creates the data folder
    except StoreError as e:
        return jsonify({'error': str(e)}), 500
    if step not in STEPS:
        return jsonify({'error': 'bad step'}), 404
    try:
        start_step(step, folder, data)
    except Refused as e:
        return jsonify(e.answer), e.status
    return jsonify({'ok': True})


def _people_refusal():
    problem, can_install = people_problem() or ("People recognition can't be used.", False)
    return problem + (' Press Install on the page first.' if can_install else '')


def _alike_problem(alike):
    low, high = faces.CURRENT.alike_range
    # NaN is refused too.
    return None if low <= alike <= high else f'How alike must be from {low} to {high}'


def _take_options(data):
    """Remember what the request says about the selection and the suggestions: the weights, N,
    what is switched on, and how alike faces must be. Returns why it can't be used, or None."""
    try:
        alike = float(data.get('alike', state['alike']))
    except (TypeError, ValueError):
        alike = float('nan')
    problem = _alike_problem(alike)
    if not problem:
        state['alike'] = alike
        for switch in ('people_coverage', 'suggest_crops', 'suggest_brighter'):
            state[switch] = bool(data.get(switch, state[switch]))
        if 'weights' in data:
            w = data['weights'] or {}
            state['weights'] = {k: float(w.get(k, DEFAULT_WEIGHTS[k])) for k in CATEGORIES}
        state['topn'] = int(data.get('topn', state['topn']))
    return problem


@app.route('/api/stop/<step>', methods=['POST'])
def api_stop(step):
    """Signal a running step to cancel at its next iteration (e.g. wrong folder)."""
    if step in (*STEPS, 'export', 'install'):
        state[step]['cancel'] = True
        return jsonify({'ok': True})
    abort(404)


@app.route('/api/progress/<step>')
def api_progress(step):
    if step == 'dates':
        s = state['dates']
        return jsonify({k: v for k, v in s.items() if k != 'cancel'})
    if step in STEPS:
        s = state[step]
        running = s['running']               # first: it can end while the rest is read
        answer = {'running': running, 'progress': s['progress'], 'status': s['status'],
                  'outcome': None if running else s['outcome']}
        if step == 'cull':
            answer.update(photos=s['photos'], range=s['range'],
                          stats={'images': len(s['photos']), 'sharp': s['sharp'],
                                 'soft': s['soft'], 'blurry': s['blurry']})
        elif step == 'dedup':
            answer.update(photos=s['photos'], range=s['range'], stats={'groups': s['groups']})
        elif step == 'rank':
            answer.update(stats={'images': s['total']}, **ranking())
        elif step == 'finish':
            answer.update(ranking())
        elif step == 'people':
            answer.update(range=s['range'],
                          stats={'images': len(s['found']),
                                 'faces': sum(len(those) for _, those in s['found'].values())})
        return jsonify(answer)
    if step == 'export':
        s = state['export']
        return jsonify({k: s[k] for k in ('running', 'progress', 'status', 'result')})
    if step == 'install':
        s = state['install']
        return jsonify({k: s[k] for k in ('running', 'progress', 'status', 'error')})
    abort(404)


@app.route('/api/people/problem')
def api_people_problem():
    """Why People can't be used, and if installing helps, what that downloads, and the folder
    for files that the user downloads by hand."""
    problem, can_install = people_problem() or (None, False)
    answer = {'problem': problem, 'can_install': can_install}
    if can_install:
        answer.update(folder=str(models.models_folder()), files=[
            {'name': f.name, 'title': f.title, 'size': models.megabytes(f.size),
             'licence': f.licence, 'host': f.host, 'url': f.url}
            for f in models.missing(faces.CURRENT)])
    return jsonify(answer)


@app.route('/api/install/people', methods=['POST'])
def api_install_people():
    """Start the download, or join the one that is running. Nothing in the request matters:
    what is downloaded, and from where, is fixed in the code."""
    s = state['install']
    with _install_lock:
        if not s['running']:
            problem = people_problem()
            if problem and not problem[1]:
                return jsonify({'error': problem[0]}), 400
            s.update(running=True, cancel=False, progress=0, status='Connecting…', error=None)
            threading.Thread(target=run_install, daemon=True).start()
    return jsonify({'ok': True})


@app.route('/api/people')
def api_people():
    """The people in the photos of the last run, with how `alike` their faces must
    be, and separately those whom the user ignores. Only compares what is in memory, so
    the page can ask whenever that changes."""
    entry = faces.CURRENT
    alike = request.args.get('alike', entry.alike, type=float)
    problem = _alike_problem(alike)
    if problem:
        return jsonify({'error': problem}), 400
    found, marks = state['people']['found'], state['people']['ignored']
    people, partly, small = everyone({name: those for name, (_, those) in found.items()},
                                     alike, entry.smallest)
    people, ignored = without_ignored(people, marks)

    def as_json(sample):
        photo, _ = found[sample.photo]
        return {'name': photo.name, 'path': str(photo.path), 'number': sample.number,
                'ignored': sample.number in marks.get(sample.photo, ()),
                'thumb': _face_url(photo, sample.number)}
    return jsonify({'people': [[as_json(s) for s in person] for person in people],
                    'ignored': [[as_json(s) for s in person] for person in ignored],
                    'partly': [as_json(s) for s in partly],
                    'small': [as_json(s) for s in small]})


@app.route('/api/people/ignore', methods=['POST'])
def api_ignore_people():
    """Ignore `faces` that the People view shows, or no longer. The page names the faces
    and not a person, because the slider can have changed who is a person meanwhile."""
    data = request.get_json() or {}
    asked, ignored = data.get('faces'), data.get('ignored')
    if not isinstance(asked, list) or not asked or not isinstance(ignored, bool):
        return jsonify({'error': 'Say which faces, and whether to ignore them'}), 400
    entry = faces.CURRENT
    try:
        with _ignore_lock, open_store() as store:
            those = [_known_face(face) for face in asked]
            if None in those:
                return jsonify({'error': 'Photo Curator no longer has these faces. '
                                         'Please run People again'}), 404
            store.set_ignored(those, entry.step, entry.version, ignored)
            # The selection follows at once. Each has its own folder: they can differ.
            for known, folder in ((state['people'], state['people']['src_folder']),
                                  (state['rank']['people'], state['rank']['src_folder'])):
                if known:
                    known['ignored'] = store.ignored_faces(folder, entry.step, entry.version)
    except StoreError as e:
        return jsonify({'error': str(e)}), 500
    return jsonify({'ok': True})


@app.route('/api/people/delete', methods=['POST'])
def api_delete_people():
    """Delete all face data, of every folder, and also what this program has in memory. Like
    `models remove people`, but the model file stays, because it isn't personal."""
    with _run_lock:
        if any(state[step]['running'] for step in (*STEPS, 'export')):
            return jsonify({'error': 'Wait until the current step is done, or stop it first'}), 400
        # So that a request that has already begun brings nothing back.
        with _ignore_lock, _face_lock:
            state['people'].update(_new_people())
            state['rank'].update(people=None, covered=None)
            # How light faces are follows from these. What was accepted stays.
            state['rank']['search'].update(brighter={}, brighter_searched=set())
            deleted, problems = False, []
            for delete in (lambda: delete_measured(faces.STEP_PREFIX),
                           folders.delete_face_thumbnails):
                try:
                    deleted = bool(delete()) or deleted
                except (StoreError, OSError) as e:
                    logger.error(f"deleting face data failed: {e}")
                    problems.append(str(e))
    if problems:
        return jsonify({'error': f'Not everything could be deleted: {". ".join(problems)}'}), 500
    return jsonify({'deleted': deleted, 'damaged': [str(path) for path in damaged_files()]})


def _known_face(face):
    """(its Photo, its number) of a face in the People view that a request names, or None."""
    face = face if isinstance(face, dict) else {}
    path, number = face.get('path'), face.get('number')
    if not isinstance(path, str) or type(number) is not int:
        return None
    photo, those = state['people']['found'].get(Path(path).name, (None, []))
    return (photo, number) if 0 <= number < len(those) and str(photo.path) == path else None


@app.route('/api/crops/problems')
def api_crop_problems():
    return jsonify({'problems': suggestion_problems(faces.FINDER, bodies.CURRENT)})


@app.route('/api/brighter/problems')
def api_brighter_problems():
    return jsonify({'problems': suggestion_problems(faces.FINDER)})


@app.route('/api/crop')
def api_crop():
    """A crop of a ranked photo: a suggested one by its kind, the accepted one, the whole
    photo, to compare them in the same size and colours, or what is `used` now."""
    photo, kind = _ranked_photo(request.args.get('path', '')), request.args.get('kind')
    if not photo:
        abort(404)
    box = (state['rank']['crops'].get(photo.name) if kind == 'accepted'
           else WHOLE if kind == 'whole' else _used_box(photo.name) if kind == 'used'
           else _suggested_box(photo, kind))
    return _send_picture(photo, box, state['rank']['brighter'].get(photo.name))


@app.route('/api/brighter')
def api_brighter():
    """A ranked photo with an accepted or suggested brighter version: that version, by its
    `kind`, or the photo as it is. Only the part that the user accepted, if there is one."""
    photo, kind = _ranked_photo(request.args.get('path', '')), request.args.get('kind')
    if not photo:
        abort(404)
    accepted = state['rank']['brighter'].get(photo.name)
    those = {**_suggested_brighter(photo.name), **({'accepted': accepted} if accepted else {})}
    if not those or kind not in ('before', *those):
        abort(404)
    # Larger than a crop, because only one is shown at a time.
    return _send_picture(photo, _used_box(photo.name), those.get(kind), 2048)


@app.route('/api/brighter', methods=['POST'])
def api_accept_brighter():
    """Accept a brighter version that is suggested for a photo, by its `kind`, or with null
    keep the photo as it is. The page can't choose how much brighter: that always follows the
    rules in brighter.py."""
    data = request.get_json(silent=True)
    if (not isinstance(data, dict) or set(data) != {'path', 'kind'}
            or data['kind'] not in (None, 'little', 'full')):
        return jsonify({'error': 'Say which photo, and which version to use'}), 400
    photo = _ranked_photo(data['path'])
    if not photo:
        return jsonify({'error': 'Photo Curator no longer has this photo. '
                                 'Please run Rank again'}), 404
    s = state['rank']
    try:
        with _accepted_lock, open_store() as store:
            suggested = _suggested_brighter(photo.name)
            how = suggested.get(data['kind'])
            if not (how or data['kind'] is None and (suggested or photo.name in s['brighter'])):
                return jsonify({'error': 'Photo Curator no longer has this suggestion. '
                                         'Please look for brighter versions again'}), 404
            store.set_brighter(photo, how)
            s['brighter'] = store.brighter(s['src_folder'])
            s['kept'] = store.kept_as_they_are(s['src_folder'])
    except StoreError as e:
        return jsonify({'error': str(e)}), 500
    return jsonify({'ok': True, **ranking()})


@app.route('/api/crop', methods=['POST'])
def api_accept_crop():
    """Accept a suggested crop, by its `kind`, or with null use the whole photo again. The
    page can't choose another part: a crop always follows the rules in crops.py."""
    data = request.get_json(silent=True)
    if (not isinstance(data, dict) or set(data) != {'path', 'kind'}
            or data['kind'] not in (None, 'same', 'vertical')):
        return jsonify({'error': 'Say which photo, and which suggestion to use'}), 400
    photo = _ranked_photo(data['path'])
    if not photo:
        return jsonify({'error': 'Photo Curator no longer has this photo. '
                                 'Please run Rank again'}), 404
    box = data['kind'] and _suggested_box(photo, data['kind'])
    if data['kind'] and not box:
        return jsonify({'error': 'Photo Curator no longer has this suggestion. '
                                 'Please look for crops again'}), 404
    s = state['rank']
    try:
        with _accepted_lock, open_store() as store:
            store.set_crop(photo, box)
            s['crops'] = store.crops(s['src_folder'])
    except StoreError as e:
        return jsonify({'error': str(e)}), 500
    return jsonify({'ok': True, **ranking()})


@app.route('/api/weights', methods=['POST'])
def api_weights():
    """Everything that changes the selection without measuring anything."""
    data = request.get_json() or {}
    problem = _take_options(data)
    if problem:
        return jsonify({'error': problem}), 400
    return jsonify({'ok': True, **ranking()})


@app.route('/api/exclude', methods=['POST'])
def api_exclude():
    """Remove a photo from the selection. In Rank, which is about the best N photos, the next
    one takes its place. In Finish, the others stay as they are, and there is one less."""
    data = request.get_json() or {}
    if data.get('path'):
        state['taken_out' if data.get('step') == 'finish' else 'excluded'].add(data['path'])
    return jsonify({'ok': True, **ranking()})


@app.route('/api/restore', methods=['POST'])
def api_restore():
    data = request.get_json() or {}
    if data.get('all'):
        state['excluded'].clear()
        state['taken_out'].clear()
    elif data.get('path'):
        state['excluded'].discard(data['path'])
        state['taken_out'].discard(data['path'])
    return jsonify({'ok': True, **ranking()})


@app.route('/api/toggle-status', methods=['POST'])
def api_toggle_status():
    """Manually set a photo's tier (client cycles Sharp→Soft→Blurry). Only a
    label, which later Cull runs keep: the file stays where it is."""
    data = request.get_json() or {}
    path = data.get('path', '')
    tier = data.get('tier', 'sharp')
    if tier not in TIERS:
        tier = 'sharp'
    with _marks_lock:
        s = state['cull']
        photo = next((p for p in s['photos'] if p['path'] == path), None)
        if not photo:
            return jsonify({'error': 'photo not found'}), 404
        try:
            with open_store() as store:
                store.set_mark(path, tier)
                marks = store.marks(s['src_folder'])
        except StoreError as e:
            return jsonify({'error': str(e)}), 500
        now_kept = tier != 'blurry'
        known, same_folder = state['rank']['people'], (
            state['rank']['src_folder'] == s['src_folder'])
        if known and same_folder:
            # People Coverage follows the marks at once, also before Rank runs again.
            known['left_out'] = known['left_out_with'](marks)
        if now_kept != photo['kept']:
            _outdate_dedup(s['src_folder'])
            if same_folder:
                state['rank']['cull_changed'] = True
        badge, bt = _badge_for(tier, False)
        photo.update({'tier': tier, 'kept': now_kept, 'rejected': not now_kept,
                      'badge': badge, 'badgeType': bt})
        sp = s['sharp_paths']
        if path in sp:
            sp.remove(path)
        if now_kept:
            sp.append(path)
        s['sharp'] = sum(1 for p in s['photos'] if p['tier'] == 'sharp')
        s['soft'] = sum(1 for p in s['photos'] if p['tier'] == 'soft')
        s['blurry'] = sum(1 for p in s['photos'] if p['tier'] == 'blurry')
        return jsonify({'ok': True, 'tier': tier, 'kept': now_kept, 'badge': badge, 'badgeType': bt,
                        'sharp': s['sharp'], 'soft': s['soft'], 'blurry': s['blurry']})


# --------------------------------------------------------------------------- #
#  EXPORT
# --------------------------------------------------------------------------- #
_export_lock = threading.Lock()     # two requests at once must not both start


def run_export(paths, photo_folder, output, profile, crops, name=None, brighter=None):
    """Export photos in the background. Works on its own copy of the ranked list, of the
    accepted crops and of the brighter versions, so new weights or another folder don't
    affect it."""
    s = state['export']

    def on_progress(done, total, name):
        s['progress'] = int(done / total * 100)
        s['status'] = f"Exporting {name} ({done + 1}/{total})"

    try:
        result = export_photos(paths, photo_folder, output, profile,
                               on_progress, lambda: s['cancel'], crops, name, brighter=brighter)
        s['result'] = asdict(result)
        s['progress'] = 100
        s['status'] = (f"{'Stopped' if result.stopped else 'Done'} · exported "
                       f"{result.exported} of {result.total} photos"
                       + (f" · {len(result.failed)} failed" if result.failed else ''))
    except Exception as e:
        logger.error(f"export failed: {e}", exc_info=True)
        s['status'] = f"Error: {getattr(e, 'strerror', None) or e}"
    finally:
        s['running'] = False


@app.route('/api/export', methods=['POST'])
def api_export():
    """Start exporting the TOP N as ranked now, with a profile, to a new folder
    in the output folder. Without one, that is a folder with today's date in the downloads."""
    data = request.get_json() or {}
    profile = PROFILES.get(data.get('profile'))
    if not profile:
        return jsonify({'error': 'Unknown export profile'}), 400
    try:
        topn = int(data.get('topn', state['topn']))
    except (TypeError, ValueError):
        topn = 0
    if topn < 1:
        return jsonify({'error': 'The number of photos must be at least 1'}), 400
    # Together, or a Rank of another folder that starts now could write that one's photos into
    # the folder that they are in: the output is checked against the folder that is read here.
    with _ranking_lock:
        ranked = state['rank']
        folder = ranked['src_folder']      # state['folder'] follows Browse
        paths = [item['path'] for item in build_topn(topn=topn)]
        crops = to_apply(ranked['photos'], ranked['crops'])
        light = to_apply(ranked['photos'], ranked['brighter'])
    if not folder or not Path(folder).is_dir():
        return jsonify({'error': 'Rank a folder first'}), 400
    output, name = str(data.get('output') or '').strip(), None
    if not output:
        output, name = str(export.downloads_folder()), dated_name()
    problem = output_problem(output, folder)
    if problem:
        return jsonify({'error': problem, 'missing': not Path(output).is_dir()}), 400
    if not paths:
        return jsonify({'error': 'There are no ranked photos to export'}), 400
    s = state['export']
    with _export_lock:
        if s['running']:
            return jsonify({'error': 'An export is already running'}), 409
        s.update({'running': True, 'cancel': False, 'progress': 0,
                  'status': 'Preparing…', 'result': None})
    threading.Thread(target=run_export, args=(paths, folder, output, profile, crops, name, light),
                     daemon=True).start()
    return jsonify({'ok': True})


if __name__ == '__main__':
    paths.prepare_cache_folder()
    # Bind to loopback only — never reachable from the local network.
    app.run(host='127.0.0.1', port=PORT, debug=False, threaded=True)
