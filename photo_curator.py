#!/usr/bin/env python3
"""
Photo Curator — full pipeline (Cull · Dedup · Rank · Finish)
=============================================================================
The page, for the four steps:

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

The page's markup is in web/templates/page.html, its styles and its script are in
web/static/.

Uses cv2, numpy, Pillow and Flask, and for RAW and HEIC photos rawpy and pillow-heif.
Offline, except for that download. Port 5014.
"""

import os
import json
import time
import hashlib
import logging
import mimetypes
import threading
import subprocess
import uuid
from collections import deque
from contextlib import contextmanager
from itertools import islice
from pathlib import Path
from dataclasses import asdict, replace
from functools import partial
from typing import Callable, NamedTuple
from urllib.parse import quote

from flask import (Flask, render_template, request, jsonify, make_response, send_file,
                   abort)
from PIL import Image, ImageOps

from curator import (bodies, coverage, dates, decide, export, faces, folders, images, models,
                     paths)
from curator.brighter import a_little
from curator.decide import weighted_overall
from curator.export import PROFILES, dated_name, export_photos, output_problem, write_preview
from curator.folders import (IMG_EXTS, fmt_of, folder_problem, ftype_label, list_images,
                             same_folder)
from curator.images import (HAS_HEIF, HAS_RAWPY, is_heif, is_raw, needs_jpeg_preview,
                            open_image_pil)
from curator.measure import CHANGED
from curator.models import IncludedError, ModelError
from curator.people import everyone, without_ignored
from curator.pipeline import (SETTINGS, Analysis, changed, defaults, described, outdated_by,
                              to_apply, with_everyone)
from curator.store import (TIERS, Photo, StoreError, damaged_files, delete_measured, notice,
                           open_store)
from curator.workers import Stopped

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__, template_folder='web/templates', static_folder='web/static')

# On Windows, Python takes these types from the registry, where another program can have changed
# them. With `nosniff`, below, the browser refuses a script or a stylesheet of a wrong type.
mimetypes.add_type('text/javascript', '.js')
mimetypes.add_type('text/css', '.css')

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
    logger.warning("will be IGNORED.")
    logger.warning("If you run from source, run this in the source folder:")
    logger.warning("    pip install -r requirements.txt -c packaging/constraints.txt")
    logger.warning("then restart Photo Curator. A bundle includes rawpy: if you")
    logger.warning("use one, download it again.")
    logger.warning("=" * 64)
if not HAS_HEIF:
    logger.warning("=" * 64)
    logger.warning("pillow-heif is NOT installed — HEIC/HEIF files (iPhone")
    logger.warning("photos) will be IGNORED.")
    logger.warning("If you run from source, run this in the source folder:")
    logger.warning("    pip install -r requirements.txt -c packaging/constraints.txt")
    logger.warning("then restart Photo Curator. A bundle includes pillow-heif: if you")
    logger.warning("use one, download it again.")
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


# A range of dates without a limit: the start and the end as in curator/dates.py.
ALL_DATES = {'start': None, 'end': None}


# The fields of a step that say whether it runs, for which folder it was started, and how it
# ended: `outcome` is 'finished', 'stopped' or 'failed'. Only starting and ending a step writes
# them, except that a request to stop sets `cancel`.
NOT_RUNNING = {'running': False, 'cancel': False, 'started_for': None, 'outcome': None}


def _blank():
    """The fields that every step has. `settings` is the Settings that its results were made with,
    `src_folder` the name of the folder that they are from, as the request had it, and `place`
    the folder itself: its realpath() when the step started, because a link can point to another
    one later. All three are None before the step has run."""
    return {**NOT_RUNNING, 'progress': 0, 'status': 'Idle', 'photos': [], 'settings': None,
            'src_folder': None, 'place': None}


def _range_of(step):
    """The range of dates that the results of a step are from, as the answers have it."""
    settings = state[step]['settings']
    return {end: settings and getattr(settings, end) for end in ALL_DATES}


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
    they are. `without_dedup` says why Rank didn't build on the last Dedup, or is empty.
    `cull_changed` says whether the user changed since then which photos Cull keeps, `replaced`
    whether Cull or Dedup was started again for the folder since then, and `complete`
    whether all of `scores` are there."""
    return {**_blank(), 'scores': [], 'left_out': [], 'total': 0, 'people': None, 'covered': None,
            'photos': {}, 'crops': {}, 'brighter': {}, 'kept': set(), 'search': _no_search(),
            'without_dedup': '', 'cull_changed': False, 'replaced': False, 'complete': False}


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
        # A Settings, replaced as a whole by _put_options(). Each step has its own range of dates,
        # and the export's request names the profile, so those fields stay as they are.
        'settings': defaults(),
        'excluded': set(),          # paths of photos removed in Rank: the next one moves up
        'taken_out': set(),         # and in Finish: nothing takes their place
        'dates': _no_dates(),
        'places': {},               # for _known_place()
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


def _as_name(folder):
    """A folder's name without what doesn't matter in it, such as a separator at the end, and on
    Windows its case. Follows no link, because it looks at nothing on the disk."""
    return os.path.normcase(os.path.normpath(folder))


def _known_place(folder):
    """Where a folder of this name was when a step was last started for it, or None if none was.
    For a name that nobody checked: on Windows, looking up one such as //server/share would make
    the system contact that computer."""
    return state['places'].get(_as_name(folder)) if folder else None


def empty(step, folder, settings, selected=None):
    """Forget the last results of a claimed step, and remember the settings that the new ones are
    made with. Returns those: `settings` with the dates that the step uses. `selected` is the range
    of dates that is selected on the page, or None for all. It only counts if there is no
    range_from() an earlier step. A request to stop stays."""
    new = {field: value for field, value in NEW_ENTRY[step]().items() if field not in NOT_RUNNING}
    if step != 'finish':                     # which has its photos from the ranking
        settings = replace(settings, **_range_for(step, folder, settings, selected))
    place = state['places'][_as_name(folder)] = os.path.realpath(folder)
    new.update(src_folder=str(folder), place=place, settings=settings,
               status='Scanning…' if step == 'cull' else 'Preparing…')
    # The name counts too: the page would show that ranking as the one of this folder.
    if step in ('cull', 'dedup') and (state['rank']['src_folder'] == str(folder)
                                      or same_folder(state['rank']['place'], folder)):
        state['rank']['replaced'] = True
    if step != 'rank':
        state[step].update(new)
        return settings
    with _ranking_lock:
        state['rank'].update(new)
        state['excluded'], state['taken_out'] = set(), set()
    return settings


def start_step(step, folder, data):
    """Start a step with the settings in `data`, or raise Refused. The order matters: a Stop
    counts from the claim on, also while the models are loaded, and a start that is refused
    because of a model leaves the last results as they were."""
    (work, settings, needed, selected), before = claim(
        step, folder, lambda: _asked(step, folder, data))
    try:
        try:
            loaded = [models.load(entry) for entry in needed]
        except ModelError as e:
            raise Refused(_people_refusal() if step != 'finish' else
                          ' '.join(suggestion_problems(*needed)) or f'{e}.')
        settings = empty(step, folder, settings, selected)
        before['outcome'] = None             # it was about the results that are gone now
        threading.Thread(target=work, args=(settings, *loaded), daemon=True).start()
    except BaseException:                    # or no step could be started any more
        with _run_lock:
            state[step].update(before)
        raise


def _asked(step, folder, data):
    """Remember what a request to start a step says. Returns what the thread has to call, with the
    settings that come next, in which empty() puts the dates, and then the loaded models of the
    entries after them. Last comes the range of dates that is selected."""
    settings, problem = _take_options(data)  # not yet remembered: the start can be refused
    if problem:
        raise Refused(problem)
    if step == 'finish':                     # its folder and its dates are those of the ranking
        problem = finish_problem(folder, settings)
        if problem:
            raise Refused(problem)
        settings = _put_options(data)
        needed = [faces.FINDER] + ([bodies.CURRENT] if settings.suggest_crops else [])
        names = [p['name'] for p in build_topn(settings=settings)]
        return partial(run_finish, dict(state['rank']), names), settings, needed, None
    selected, problem = _asked_range(data)
    if problem and not range_from(step, folder, settings):
        raise Refused(problem)
    settings = _put_options(data)
    state['folder'] = folder
    save_recent(folder)
    if step == 'people':
        entry = faces.CURRENT                # the one whose model is loaded
        return (lambda settings, model: run_people(folder, settings, entry, model),
                settings, [entry], selected)
    work = {'cull': run_cull, 'dedup': run_dedup, 'rank': run_rank}[step]
    needed = [faces.CURRENT] if step == 'rank' and settings.people_coverage else []
    return partial(work, folder), settings, needed, selected


@contextmanager
def _ending(step):
    """Around the work of a step: whatever ends it, it no longer runs afterwards, and `outcome`
    says how it ended. Unless that is a Stop, what ended it gets into its status. After a Stop, the
    step has said itself how far it got. A step that had nothing to do has finished, but that
    doesn't make it `complete`."""
    s, outcome = state[step], 'failed'
    try:
        yield
        outcome = 'finished'
    except Stopped:
        outcome = 'stopped'
    except Exception as e:
        logger.error(f"{step} failed: {e}", exc_info=True)
        s['status'] = f"Error: {e}"
    except BaseException as e:               # such as SystemExit, which the thread still gets
        logger.error(f"{step} ended: {e!r}", exc_info=True)
        s['status'] = ': '.join(filter(None, ['Error', type(e).__name__, str(e)]))
        raise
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
    return s['complete'] and same_folder(s['place'], folder)


def _changed_since_dedup(folder, settings):
    """Why a Rank with these settings can't build on the last Dedup of this folder, for its status.
    '' if it can, and None if there is no such Dedup, or if that kept nothing."""
    dedup = state['dedup']
    if not (_is_complete('dedup', folder) and dedup['kept_paths']):
        return None
    if dedup['outdated']:                    # one note is enough: one Dedup cures both
        return 'Cull changed'
    labels = [SETTINGS[name].label for name in outdated_by('dedup', dedup['settings'], settings)]
    return f"{' and '.join(labels)} changed since Dedup" if labels else ''


def _usable_dedup(folder, settings):
    """Whether a Rank with these settings can build on the last Dedup."""
    return _changed_since_dedup(folder, settings) == ''


def range_from(step, folder, settings):
    """The earlier step whose range of dates this step has to use for the folder with these
    settings, or None if it uses the one that is selected on the page. With another range than
    Cull had, photos that Cull never saw could get into the TOP N."""
    if step != 'cull' and _is_complete('cull', folder):
        return 'cull'
    return 'dedup' if step == 'rank' and _usable_dedup(folder, settings) else None


def _range_for(step, folder, settings, selected):
    source = range_from(step, folder, settings)
    return _range_of(source) if source else dict(selected or ALL_DATES)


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


def run_cull(folder, settings):
    """Only start_step() starts this, like the function of every step. It has claimed the step and
    emptied its entry before, and `settings` has the range of dates."""
    s, clock, last_shown = state['cull'], _Clock(), [0.0]
    with _ending('cull'):
        _outdate_dedup(s['place'])
        with open_store() as store:
            analysis = Analysis(store, folder, settings)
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
    if same_folder(state['dedup']['place'], folder):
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
def run_dedup(folder, settings):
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
            analysis = Analysis(store, folder, settings)
            if not _narrow(analysis, s):
                return
            names = _culled_names(analysis)
            if names is None:
                names = list(analysis.photos)
            # Honor the Cull file-type filter (RAW / JPG / specific format), and
            # collapse RAW+JPG pairs of the same frame (setting in Dedup panel).
            names, _, _ = decide.without_other_types(names, analysis.settings)
            if not names:
                _say(s, ('No images' if settings.type == 'all'
                         else f'No {ftype_label(settings.type)} images to dedup') + _unread(analysis))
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
            # Like Cull, count only what could be measured. Rank gets the others too, and tries again.
            of = len(set(names).difference(analysis.problems))
            unique = len(set(analysis.best()).difference(analysis.problems))
            _say(s, f"Done in {clock.elapsed()} · {unique} unique of {of} "
                    f"({unique/max(of, 1)*100:.0f}%) · {of - unique} dupes"
                    f"{_unread(analysis)}{_changed(analysis)}")


# --------------------------------------------------------------------------- #
#  RANK
# --------------------------------------------------------------------------- #
# Held while the last ranking is read, and while Rank empties it to start again. So a request
# never gets a part of the old ranking and a part of the empty one. No other lock is taken
# while it is held.
_ranking_lock = threading.Lock()


def with_people(topn, settings):
    """(what the selection is made from, and what with_everyone() returns) with People
    Coverage, or None if it is off or Rank hasn't looked for everyone yet. The page asks often, so
    the last result is kept until something changes."""
    s = state['rank']
    known = s['people']
    if not settings.people_coverage or not known:
        return None
    removed = frozenset(state['excluded'])
    left_out = known['left_out'] | {Path(path).name for path in removed}
    made_from = (known, topn, settings.alike, left_out, settings.weights, known['ignored'])
    last = s['covered']
    if last and last[0][0] is known and last[0][1:] == made_from[1:]:
        return last
    scores = [x for x in s['scores'] if x.path not in removed]
    others = s['left_out'] + [x for x in s['scores'] if x.path in removed]
    s['covered'] = result = (made_from, *with_everyone(
        scores, others, made_from[4], topn, known['groups'], left_out,
        {name: those for name, (_, those) in known['found'].items()}, known['sharpness'],
        settings.alike, known['ignored']))
    return result


def build_topn(topn=None, settings=None):
    settings = settings or state['settings']
    topn, weights = topn or settings.top, settings.weights
    rank_state, excluded = state['rank'], state['excluded']
    covered = with_people(topn, settings)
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
            **improvements_of(s.filename, settings), 'rank': rank, 'score': f"{ov:.1f}",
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


def who_appears(settings):
    """For the page: who appears in the TOP N, or why that isn't known. None without
    People Coverage, or if nothing was ranked."""
    s = state['rank']
    if not settings.people_coverage or not (s['running'] or s['scores'] or s['left_out']):
        return None
    covered = with_people(settings.top, settings)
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


def improvements_of(name, settings):
    """For the page: the crops and the brighter version of a ranked photo, and a thumbnail
    with everything that was accepted. Without any, there is nothing to say."""
    s = state['rank']
    result = {**crops_of(name, settings), **brighter_of(name, settings)}
    if name in s['crops'] or name in s['brighter']:
        result['accepted_thumb'] = _crop_url(s['photos'][name], 'used', _used_box(name))
    return result


def brighter_of(name, settings):
    s = state['rank']
    accepted = s['brighter'].get(name)
    suggested = s['search']['brighter'].get(name) if settings.suggest_brighter else None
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


def crops_of(name, settings):
    s = state['rank']
    accepted = s['crops'].get(name)
    suggested = s['search']['suggested'].get(name, []) if settings.suggest_crops else []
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


def suggestions(names, settings):
    """For the page: for each kind of suggestion, whether the photos of the TOP N, with these
    `names`, were searched for it, or None if it is off or if nothing was ranked. And what the
    user can do if some were not."""
    search, ranked = state['rank']['search'], ranked_folder()
    crops = ({'complete': search['searched'].issuperset(names)}
             if ranked and settings.suggest_crops else None)
    light = ({'complete': search['brighter_searched'].issuperset(names)}
             if ranked and settings.suggest_brighter else None)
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


def _is_ranked(folder):
    """Whether the TOP N is from this folder."""
    return ranked_folder() is not None and same_folder(state['rank']['place'], folder)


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
        settings = state['settings']         # once: another request can replace it meanwhile
        photos = build_topn(settings=settings)
        return {'folder': ranked_folder(), 'photos': photos, 'coverage': who_appears(settings),
                'range': _range_of('rank'),
                'removed': len(state['excluded'] | state['taken_out']),
                'taken_out': len(state['taken_out']), 'cull_changed': state['rank']['cull_changed'],
                'without_dedup': state['rank']['without_dedup'], 'only_scored': only_scored(),
                **suggestions([p['name'] for p in photos], settings)}


def run_rank(folder, settings, model=None):
    """With the loaded model of faces.CURRENT, it also finds out what People Coverage needs."""
    s, clock = state['rank'], _Clock()
    with _ending('rank'):
        with open_store() as store:
            analysis = Analysis(store, folder, settings)
            if not _narrow(analysis, s):
                return
            with _accepted_lock:
                s.update(photos=analysis.photos, crops=store.crops(folder),
                         brighter=store.brighter(folder), kept=store.kept_as_they_are(folder))
            # Prefer a COMPLETED Dedup on this folder, then a COMPLETED Cull on this
            # folder; otherwise rank the whole folder. Never chain off a partial run,
            # or off a Dedup from before the latest Cull decisions, or with another file type or
            # RAW+JPG setting: what it kept can lack the photos that are asked for now.
            dd = state['dedup']
            culled, why = _culled_names(analysis), _changed_since_dedup(folder, settings)
            if why == '':
                names, chain = _names_in(analysis, dd['kept_paths']), 'dedup survivors'
                analysis.use_groups(dd['grouping'])
            elif culled is not None:
                names, chain = culled, 'sharp photos'
            else:
                names, chain = list(analysis.photos), 'all photos'
            if why:
                chain += f' · {why}, run Dedup again to leave out duplicates'
            # Honor the Cull file-type filter (RAW / JPG / specific format), and
            # collapse RAW+JPG pairs too (covers ranking straight from Cull/folder).
            before = len(names)
            names, reasons, npairs = decide.without_other_types(names, analysis.settings)
            if settings.type != 'all':
                of_type = before - sum(r == 'other type' for r in reasons.values())
                chain += f' · {ftype_label(settings.type)} only ({of_type} of {before})'
            if npairs:
                chain += f' · {npairs} RAW+JPG pairs → {settings.pairs.upper()}'

            skip = set(names)
            if culled is not None:
                skip.update(state['cull']['unread'])
            others = [name for name in analysis.photos if name not in skip]
            scored, in_folder = len(names) + len(others), len(analysis.photos)
            everything = scored + (2 * in_folder if model else 0)
            s['total'] = len(names)
            s['without_dedup'] = why if why and names else ''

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
                                           src_folder=str(folder), place=s['place'],
                                           settings=settings)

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
                _say(s, ('No images to rank' if settings.type == 'all'
                         else f'No {ftype_label(settings.type)} images to rank') + unread)


def _not_searched(count, what):
    return (f" · couldn't look for {what} in {count} photo{'' if count == 1 else 's'}"
            if count else '')


# --------------------------------------------------------------------------- #
#  FINISH
# --------------------------------------------------------------------------- #
def finish_problem(folder, settings):
    """Why improvements can't be looked for in the photos of this folder now, or None."""
    if not _is_ranked(folder):
        return 'Rank this folder first'
    if not (settings.suggest_crops or settings.suggest_brighter):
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


def run_finish(ranking, names, settings, finder, body_model=None):
    """Look for improvements to suggest in the photos of the TOP N, with these `names`, of a
    `ranking`, state['rank'] as it was when this was started. With the loaded model of
    faces.FINDER: for crops if there is also that of bodies.CURRENT, and for brighter versions if
    the settings say so.
    Doesn't change which photos are selected."""
    s, search = state['finish'], ranking['search']
    clock, found, light = _Clock(), {}, faces.FINDER
    with _ending('finish'):
        with open_store() as store:
            analysis = Analysis(store, ranking['src_folder'], settings,
                                photos={name: ranking['photos'][name] for name in names})
            pace, kinds = _Pace(analysis.at_once), []
            if settings.suggest_brighter:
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


def run_people(folder, settings, entry, model):
    """Find the faces in all photos of the folder that are in the range of dates. Uses nothing
    else from the other steps, and changes nothing for them."""
    s, clock, found = state['people'], _Clock(), {}
    with _ending('people'):
        with open_store() as store:
            analysis = Analysis(store, folder, settings)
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
#  Routes
# --------------------------------------------------------------------------- #
def _request_body():
    """The JSON object of the request. Anything else in JSON ends the request with 400. For what is
    no JSON, Flask has its own answer."""
    data = request.get_json()
    if not isinstance(data, dict):
        abort(make_response({'error': 'The request must be a JSON object'}, 400))
    return data


@app.route('/')
def index():
    return render_template(
        'page.html', profiles=[asdict(p) for p in PROFILES.values()],
        downloads=export.downloads_folder().name, settings=described(),
        people={'smallest': faces.CURRENT.smallest})


@app.route('/api/state')
def api_state():
    """What the app holds for the page, which asks when it is loaded and when it follows a step
    that it didn't start. Changes nothing, and waits for no lock. The ranking doesn't count once
    Cull or Dedup was started again for its folder: the page that did that stops showing it."""
    running = next((step for step in STEPS if state[step]['running']), None)
    return jsonify({'folder': state['folder'], 'running': running,
                    'running_folder': state[running]['started_for'] if running else None,
                    'ranked_folder': None if state['rank']['replaced'] else ranked_folder(),
                    'options': _options()})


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
    folder = _request_body().get('folder')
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
    one is from. None is the selected one, which only the page knows. Any page in the browser can
    send this request, so it doesn't look the folder up: a link, or another case of the name, is
    only known once a step was started for it."""
    folder, settings = _known_place(request.args.get('folder')), state['settings']
    has_results = {'dedup': _is_complete('dedup', folder),
                   'rank': _is_ranked(folder),
                   'people': bool(state['people']['found'])
                   and same_folder(state['people']['place'], folder)}

    def about(step):
        source = range_from(step, folder, settings)
        return {'used': _range_of(step) if has_results[step] else None,
                'next': _range_of(source) if source else None, 'from': source}
    return jsonify({step: about(step) for step in has_results})


@app.route('/api/run/<step>', methods=['POST'])
def api_run(step):
    """Start a step. What is wrong with the request itself is refused first, in the same way
    whether a step runs or not."""
    if step not in STEPS:
        return jsonify({'error': 'bad step'}), 404
    data = _request_body()
    folder = data.get('folder')
    problem = folder_problem(folder) or _take_options(data)[1]
    if problem:
        return jsonify({'error': problem}), 400
    try:
        open_store().close()        # only now: this creates the data folder
    except StoreError as e:
        return jsonify({'error': str(e)}), 500
    try:
        start_step(step, folder, data)
    except Refused as e:
        return jsonify(e.answer), e.status
    return jsonify({'ok': True})


def _people_refusal():
    problem, can_install = people_problem() or ("People recognition can't be used.", False)
    return problem + (' Press Install on the page first.' if can_install else '')


# Held while the settings are read, changed and put back, so that two requests at once don't undo
# each other's changes. No other lock is taken while it is held.
_settings_lock = threading.Lock()


def _take_options(data):
    """The settings that the app would have with those in the request: (they, None), or (None, why
    one can't be used). Changes nothing."""
    return changed(state['settings'], data)


def _put_options(data):
    """Remember the settings in a request, and return all that the app has then. If one can't be
    used, raise Refused and change nothing."""
    with _settings_lock:
        settings, problem = _take_options(data)
        if problem:
            raise Refused(problem)
        state['settings'] = settings
    return settings


def _options():
    """The settings that the app holds, with the names that a request has for them."""
    held = state['settings']
    return {setting.in_request: getattr(held, name) for name, setting in SETTINGS.items()}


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
            answer.update(photos=s['photos'], range=_range_of(step),
                          stats={'images': len(s['photos']), 'sharp': s['sharp'],
                                 'soft': s['soft'], 'blurry': s['blurry']})
        elif step == 'dedup':
            answer.update(photos=s['photos'], range=_range_of(step), stats={'groups': s['groups']})
        elif step == 'rank':
            answer.update(stats={'images': s['total']}, **ranking())
        elif step == 'finish':
            answer.update(ranking())
        elif step == 'people':
            answer.update(range=_range_of(step),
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
    _, problem = _take_options({'alike': alike})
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
    try:
        _put_options(_request_body())
    except Refused as e:
        return jsonify(e.answer), e.status
    return jsonify({'ok': True, 'options': _options(), **ranking()})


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
        known = state['rank']['people']
        was_ranked = same_folder(state['rank']['place'], s['place'])
        if known and was_ranked:
            # People Coverage follows the marks at once, also before Rank runs again.
            known['left_out'] = known['left_out_with'](marks)
        if now_kept != photo['kept']:
            _outdate_dedup(s['place'])
            if was_ranked:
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
    data = _request_body()
    profile = PROFILES.get(data.get('profile'))
    if not profile:
        return jsonify({'error': 'Unknown export profile'}), 400
    # Only TOP N is asked for here: the selection is made with the held settings. An export doesn't
    # change what the app holds.
    settings, problem = _take_options({k: v for k, v in data.items() if k == 'topn'})
    if problem:
        return jsonify({'error': problem}), 400
    # Together, or a Rank of another folder that starts now could write that one's photos into
    # the folder that they are in: the output is checked against the folder that is read here.
    with _ranking_lock:
        ranked = state['rank']
        folder = ranked['src_folder']      # state['folder'] follows Browse
        paths = [item['path'] for item in build_topn(topn=settings.top)]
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
