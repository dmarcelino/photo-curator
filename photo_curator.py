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
import time
import logging
import mimetypes
import threading
from collections import deque
from contextlib import contextmanager
from itertools import islice
from pathlib import Path
from dataclasses import asdict, replace
from functools import partial

from flask import (Flask, render_template, request, jsonify, make_response, send_file,
                   abort)

from curator import dates, decide, export, faces, folders, improvements, models, paths
from curator.export import PROFILES, dated_name, export_photos, output_problem
from curator.folders import (IMG_EXTS, fmt_of, folder_problem, ftype_label, list_images,
                             same_folder)
from curator.images import HAS_HEIF, HAS_RAWPY, is_heif, is_raw, needs_jpeg_preview
from curator.measure import CHANGED
from curator.models import IncludedError, ModelError
from curator.people import everyone, without_ignored
from curator.pipeline import Analysis, described
from curator.store import (TIERS, Photo, StoreError, damaged_files, delete_measured, notice,
                           open_store)
from curator.workers import Stopped
from web import pictures, session, system
from web.session import state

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
    roots.extend(system.load_recents())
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
    for key in session.ALL_DATES:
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
        for other in session.STEPS:
            if state[other]['running']:
                raise Refused(f'{other.capitalize()} is still running. Wait for it, or stop it '
                              'first', 409, running=other, folder=state[other]['started_for'])
        prepared, before = prepare(), {field: state[step][field] for field in session.NOT_RUNNING}
        state[step].update(running=True, cancel=False, started_for=str(folder), outcome=None)
    return prepared, before


def empty(step, folder, settings, selected=None):
    """Forget the last results of a claimed step, and remember the settings that the new ones are
    made with. Returns those: `settings` with the dates that the step uses. `selected` is the range
    of dates that is selected on the page, or None for all. It only counts if there is no
    range_from() an earlier step. A request to stop stays."""
    new = {field: value for field, value in session.NEW_ENTRY[step]().items()
           if field not in session.NOT_RUNNING}
    if step != 'finish':                     # which has its photos from the ranking
        settings = replace(settings, **session._range_for(step, folder, settings, selected))
    place = state['places'][session._as_name(folder)] = os.path.realpath(folder)
    new.update(src_folder=str(folder), place=place, settings=settings,
               status='Scanning…' if step == 'cull' else 'Preparing…')
    # The name counts too: the page would show that ranking as the one of this folder.
    if step in ('cull', 'dedup') and (state['rank']['src_folder'] == str(folder)
                                      or same_folder(state['rank']['place'], folder)):
        state['rank']['replaced'] = True
    if step != 'rank':
        state[step].update(new)
        return settings
    with session._ranking_lock:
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
    settings, problem = session._take_options(data)  # not yet remembered: the start can be refused
    if problem:
        raise Refused(problem)
    if step == 'finish':                     # its folder and its dates are those of the ranking
        problem = session.finish_problem(folder, settings)
        if problem:
            raise Refused(problem)
        settings = _put_options(data)
        needed = improvements.entries_of(improvements.asked_for(settings))
        names = [p['name'] for p in session.build_topn(settings=settings)]
        return partial(run_finish, dict(state['rank']), names), settings, needed, None
    selected, problem = _asked_range(data)
    if problem and not session.range_from(step, folder, settings):
        raise Refused(problem)
    settings = _put_options(data)
    state['folder'] = folder
    system.save_recent(folder)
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
        session._outdate_dedup(s['place'])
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
                    badge, bt = session._badge_for(tier, star)
                    photos.append({'name': name, 'path': path, 'thumb': pictures.thumb_url(path),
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
                with session._marks_lock:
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
            names = session._culled_names(analysis)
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
                    {'name': c.best, 'path': path_of(c.best),
                     'thumb': pictures.thumb_url(path_of(c.best)),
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


def run_rank(folder, settings, model=None):
    """With the loaded model of faces.CURRENT, it also finds out what People Coverage needs."""
    s, clock = state['rank'], _Clock()
    with _ending('rank'):
        with open_store() as store:
            analysis = Analysis(store, folder, settings)
            if not _narrow(analysis, s):
                return
            with session._accepted_lock:
                s.update(photos=analysis.photos, crops=store.crops(folder),
                         brighter=store.brighter(folder), kept=store.kept_as_they_are(folder))
            # Prefer a COMPLETED Dedup on this folder, then a COMPLETED Cull on this
            # folder; otherwise rank the whole folder. Never chain off a partial run,
            # or off a Dedup from before the latest Cull decisions, or with another file type or
            # RAW+JPG setting: what it kept can lack the photos that are asked for now.
            dd = state['dedup']
            culled, why = session._culled_names(analysis), session._changed_since_dedup(folder, settings)
            if why == '':
                names, chain = session._names_in(analysis, dd['kept_paths']), 'dedup survivors'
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
                with session._ignore_lock:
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


def run_finish(ranking, names, settings, *loaded):
    """Look for the improvements that the settings ask for in the photos of the TOP N, with these
    `names`, of a `ranking`, state['rank'] as it was when this was started. `loaded` are the
    loaded models of improvements.entries_of() these kinds.
    Doesn't change which photos are selected."""
    s, search, clock = state['finish'], ranking['search'], _Clock()
    kinds = improvements.asked_for(settings)
    with _ending('finish'):
        # What earlier searches for this ranking found. This one adds to it.
        suggested = {kind.name: search[session._SEARCH_OF[kind.name][0]] for kind in kinds}
        searched = {kind.name: search[session._SEARCH_OF[kind.name][1]] for kind in kinds}
        with open_store() as store:
            analysis = Analysis(store, ranking['src_folder'], settings,
                                photos={name: ranking['photos'][name] for name in names})
            pace = _Pace(analysis.at_once)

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

            def not_measured(kind, found):
                """The photos with these faces that have to be measured for a kind."""
                return analysis.not_measured(
                    [name for name, those in found.items() if kind.needs(analysis, those)],
                    kind.measurement())

            def watch_faces(found):
                counted = needed = known = 0

                def other_parts(done):
                    """From the faces found so far. The photos without a result yet may need as
                    many."""
                    nonlocal counted, needed, known
                    new = dict(islice(found.items(), counted, None))
                    for kind in kinds:
                        needed += sum(kind.needs(analysis, those) for those in new.values())
                        known += len(not_measured(kind, new))
                    counted = len(found)
                    each = needed / done if done else len(kinds)
                    return (known + each * (len(names) - done)) * _LATER_LOOK

                return watching('looking for faces in', analysis.not_measured(names, *(
                    (entry.step, entry.version) for entry in (faces.CURRENT, faces.FINDER))),
                    1, other_parts)

            def watch_part(kind, found):
                if kind is None:
                    return watch_faces(found)
                new, *others = [not_measured(k, found) for k in kinds[kinds.index(kind):]]
                later = sum(map(len, others)) * _LATER_LOOK
                return watching(f'looking for {kind.what} in', new, _LATER_LOOK, lambda done: later)

            problems, gaps = {}, ''
            for kind, found in improvements.search(analysis, kinds, loaded, watch_part, suggested):
                for name in found.problems:      # an earlier search can have had more luck
                    found.suggested.pop(name, None)
                searched[kind.name].update(names)
                problems.update(found.problems)
                gaps += _not_searched(sum(reason != CHANGED for reason in
                                          found.problems.values()), kind.what)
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
                with session._ignore_lock:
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


# --------------------------------------------------------------------------- #
#  CROPS AND BRIGHTER VERSIONS
# --------------------------------------------------------------------------- #


def _send_picture(photo, box, how, size=1600):
    """A picture for the page. The browser may only keep it if it is the one that belongs to
    this address: what is accepted can have changed since the page got it."""
    f = pictures.crop_file(photo, box, how, size) if box else None
    if not f:
        abort(404)
    resp = send_file(str(f))
    current = request.args.get('v') == pictures._version(photo, box, how)
    resp.headers['Cache-Control'] = 'public, max-age=86400' if current else 'no-store'
    return resp


def _ranked_photo(path):
    """The Photo at this path in the ranked folder, or None."""
    photo = state['rank']['photos'].get(Path(path).name) if isinstance(path, str) else None
    return photo if photo and str(photo.path) == path and _safe_image_path(path) else None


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
    running = next((step for step in session.STEPS if state[step]['running']), None)
    return jsonify({'folder': state['folder'], 'running': running,
                    'running_folder': state[running]['started_for'] if running else None,
                    'ranked_folder': None if state['rank']['replaced'] else session.ranked_folder(),
                    'options': session._options()})


@app.route('/api/shortcuts')
def api_shortcuts():
    return jsonify({'sd': system.detect_sd_cards(), 'recent': system.load_recents(),
                    'rawpy': HAS_RAWPY, 'heif': HAS_HEIF})


@app.route('/api/browse', methods=['POST'])
def api_browse():
    folder = system.native_folder_dialog("Select your photo folder")
    if folder and Path(folder).is_dir():
        problem = folder_problem(folder)
        if problem:
            return jsonify({'folder': None, 'error': problem})
        state['folder'] = folder
        system.save_recent(folder)
        return jsonify({'folder': folder})
    return jsonify({'folder': None})


@app.route('/api/browse-output', methods=['POST'])
def api_browse_output():
    """Pick the folder that exports go to. Never becomes the photo folder."""
    return jsonify({'folder': system.native_folder_dialog("Select where to put your exports",
                                                          allow_new=True)})


@app.route('/api/thumb')
def api_thumb():
    p = _safe_image_path(request.args.get('path', ''))
    if not p:
        abort(404)
    f = pictures.make_thumb_file(str(p))
    if not f:
        abort(404)
    resp = send_file(str(f))
    resp.headers['Cache-Control'] = 'public, max-age=86400'
    return resp


@app.route('/api/image')
def api_image():
    p = _safe_image_path(request.args.get('path', ''))
    if not p:
        abort(404)
    f = pictures._view_file(str(p))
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
    f = session.face_file(path, number)
    if not f:
        abort(404)
    resp = send_file(str(f))
    resp.headers['Cache-Control'] = 'no-store'     # deleting face data can't reach the browser
    return resp


@app.route('/api/exif')
def api_exif():
    p = _safe_image_path(request.args.get('path', ''))
    if not p:
        abort(404)
    return jsonify(pictures.extract_exif(str(p)))


@app.route('/api/dates', methods=['POST'])
def api_dates():
    """Start reading when the photos in a folder were taken. Stops doing it for another one."""
    folder = _request_body().get('folder')
    problem = folder_problem(folder)
    if problem:
        return jsonify({'error': problem}), 400
    with _dates_lock:
        state['dates']['cancel'] = True
        state['dates'] = s = {**session._no_dates(folder), 'running': True}
    threading.Thread(target=run_dates, args=(s, folder), daemon=True).start()
    return jsonify({'ok': True})


@app.route('/api/ranges')
def api_ranges():
    """For the page: for each step after Cull, the range of dates that its results for this
    folder are from, if it has any, and the range that it would use now, with the step that this
    one is from. None is the selected one, which only the page knows. Any page in the browser can
    send this request, so it doesn't look the folder up."""
    return jsonify(session.ranges(request.args.get('folder')))


@app.route('/api/run/<step>', methods=['POST'])
def api_run(step):
    """Start a step. What is wrong with the request itself is refused first, in the same way
    whether a step runs or not."""
    if step not in session.STEPS:
        return jsonify({'error': 'bad step'}), 404
    data = _request_body()
    folder = data.get('folder')
    problem = folder_problem(folder) or session._take_options(data)[1]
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


def _put_options(data):
    """Remember the settings in a request, and return all that the app has then. If one can't be
    used, raise Refused and change nothing."""
    with _settings_lock:
        settings, problem = session._take_options(data)
        if problem:
            raise Refused(problem)
        state['settings'] = settings
    return settings


@app.route('/api/stop/<step>', methods=['POST'])
def api_stop(step):
    """Signal a running step to cancel at its next iteration (e.g. wrong folder)."""
    if step in (*session.STEPS, 'export', 'install'):
        state[step]['cancel'] = True
        return jsonify({'ok': True})
    abort(404)


@app.route('/api/progress/<step>')
def api_progress(step):
    if step == 'dates':
        s = state['dates']
        return jsonify({k: v for k, v in s.items() if k != 'cancel'})
    if step in session.STEPS:
        s = state[step]
        running = s['running']               # first: it can end while the rest is read
        answer = {'running': running, 'progress': s['progress'], 'status': s['status'],
                  'outcome': None if running else s['outcome']}
        if step == 'cull':
            answer.update(photos=s['photos'], range=session._range_of(step),
                          stats={'images': len(s['photos']), 'sharp': s['sharp'],
                                 'soft': s['soft'], 'blurry': s['blurry']})
        elif step == 'dedup':
            answer.update(photos=s['photos'], range=session._range_of(step),
                          stats={'groups': s['groups']})
        elif step == 'rank':
            answer.update(stats={'images': s['total']}, **session.ranking())
        elif step == 'finish':
            answer.update(session.ranking())
        elif step == 'people':
            answer.update(range=session._range_of(step),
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
    _, problem = session._take_options({'alike': alike})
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
                'thumb': pictures._face_url(photo, sample.number)}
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
    answer, status = session.ignore_faces(asked, ignored)
    return jsonify(answer), status


@app.route('/api/people/delete', methods=['POST'])
def api_delete_people():
    """Delete all face data, of every folder, and also what this program has in memory. Like
    `models remove people`, but the model file stays, because it isn't personal."""
    with _run_lock:
        if any(state[step]['running'] for step in (*session.STEPS, 'export')):
            return jsonify({'error': 'Wait until the current step is done, or stop it first'}), 400
        # So that a request that has already begun brings nothing back.
        with session._ignore_lock, session._face_lock:
            state['people'].update(session._new_people())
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


@app.route('/api/crops/problems')
def api_crop_problems():
    return jsonify({'problems': suggestion_problems(*improvements.CROPS.entries())})


@app.route('/api/brighter/problems')
def api_brighter_problems():
    return jsonify({'problems': suggestion_problems(*improvements.BRIGHTER.entries())})


@app.route('/api/crop')
def api_crop():
    """A crop of a ranked photo: a suggested one by its kind, the accepted one, the whole
    photo, to compare them in the same size and colours, or what is `used` now."""
    photo, kind = _ranked_photo(request.args.get('path', '')), request.args.get('kind')
    if not photo:
        abort(404)
    box = (state['rank']['crops'].get(photo.name) if kind == 'accepted'
           else session.WHOLE if kind == 'whole'
           else session._used_box(photo.name) if kind == 'used'
           else session._suggested_box(photo, kind))
    return _send_picture(photo, box, state['rank']['brighter'].get(photo.name))


@app.route('/api/brighter')
def api_brighter():
    """A ranked photo with an accepted or suggested brighter version: that version, by its
    `kind`, or the photo as it is. Only the part that the user accepted, if there is one."""
    photo, kind = _ranked_photo(request.args.get('path', '')), request.args.get('kind')
    if not photo:
        abort(404)
    accepted = state['rank']['brighter'].get(photo.name)
    those = {**session._suggested_brighter(photo.name),
             **({'accepted': accepted} if accepted else {})}
    if not those or kind not in ('before', *those):
        abort(404)
    # Larger than a crop, because only one is shown at a time.
    return _send_picture(photo, session._used_box(photo.name), those.get(kind), 2048)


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
    answer, status = session.accept_brighter(photo, data['kind'])
    return jsonify(answer), status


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
    answer, status = session.accept_crop(photo, data['kind'])
    return jsonify(answer), status


@app.route('/api/weights', methods=['POST'])
def api_weights():
    """Everything that changes the selection without measuring anything."""
    try:
        _put_options(_request_body())
    except Refused as e:
        return jsonify(e.answer), e.status
    return jsonify({'ok': True, 'options': session._options(), **session.ranking()})


@app.route('/api/exclude', methods=['POST'])
def api_exclude():
    """Remove a photo from the selection. In Rank, which is about the best N photos, the next
    one takes its place. In Finish, the others stay as they are, and there is one less."""
    data = request.get_json() or {}
    if data.get('path'):
        state['taken_out' if data.get('step') == 'finish' else 'excluded'].add(data['path'])
    return jsonify({'ok': True, **session.ranking()})


@app.route('/api/restore', methods=['POST'])
def api_restore():
    data = request.get_json() or {}
    if data.get('all'):
        state['excluded'].clear()
        state['taken_out'].clear()
    elif data.get('path'):
        state['excluded'].discard(data['path'])
        state['taken_out'].discard(data['path'])
    return jsonify({'ok': True, **session.ranking()})


@app.route('/api/toggle-status', methods=['POST'])
def api_toggle_status():
    """Manually set a photo's tier (client cycles Sharp→Soft→Blurry). Only a
    label, which later Cull runs keep: the file stays where it is."""
    data = request.get_json() or {}
    path = data.get('path', '')
    tier = data.get('tier', 'sharp')
    if tier not in TIERS:
        tier = 'sharp'
    answer, status = session.set_tier(path, tier)
    return jsonify(answer), status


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
    settings, problem = session._take_options({k: v for k, v in data.items() if k == 'topn'})
    if problem:
        return jsonify({'error': problem}), 400
    folder, paths, crops, light = session.to_export(settings.top)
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
