"""The steps of the page: starting one, its work in a thread of its own, what it says meanwhile, and
how it ends. Also the work that runs next to any step: reading the dates, installing the model for
People, and exporting."""

import logging
import os
import threading
import time
from collections import deque
from contextlib import contextmanager
from dataclasses import asdict, replace
from functools import partial
from itertools import islice

from curator import dates, decide, faces, folders, improvements, models
from curator.export import export_photos
from curator.folders import fmt_of, ftype_label, list_images, same_folder
from curator.images import is_heif, is_raw
from curator.measure import CHANGED
from curator.models import IncludedError, ModelError
from curator.pipeline import Analysis
from curator.store import (TIERS, Photo, StoreError, damaged_files, delete_measured, notice,
                           open_store)
from curator.workers import Stopped

from . import pictures, session, system
from .session import state

logger = logging.getLogger(__name__)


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
        # The photos that the user removed stay removed. Only the gaps of Finish close.
        state['taken_out'] = frozenset()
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


def people_problem():
    """(why People can't be used, whether installing helps), or None."""
    try:
        return None if models.is_installed(faces.CURRENT) else (
            'People recognition is not installed.', True)
    except IncludedError as e:
        return f"People recognition can't be used: {e}.", False
    except ModelError as e:
        return f'People recognition is damaged: {e}.', True


def _people_refusal():
    problem, can_install = people_problem() or ("People recognition can't be used.", False)
    return problem + (' Press Install on the page first.' if can_install else '')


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
#  WHAT THE STEPS SAY
# --------------------------------------------------------------------------- #
def _duration(sec):
    sec = int(max(0, sec)); h, r = divmod(sec, 3600); m, s_ = divmod(r, 60)
    return f"{h}h{m:02d}m" if h else (f"{m}m{s_:02d}s" if m else f"{s_}s")


class _Clock:
    """Elapsed and remaining time of a step. The remaining time only counts what came after
    measuring(): what a step reads before its photos, such as their dates, says nothing about
    how long a photo takes."""

    def __init__(self):
        self.start = self.since = time.time()

    def measuring(self):
        self.since = time.time()

    def elapsed(self):
        return _duration(time.time() - self.start)

    def eta(self, done, total):
        return _duration((time.time() - self.since) / max(done, 1) * (total - done))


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


def _kept_too(count):
    """For Dedup, whose list and number of unique photos have those that it couldn't compare."""
    if not count:
        return ''
    return (" · the photo that wasn't compared is kept too" if count == 1
            else f" · the {count} photos that weren't compared are kept too")


def _not_searched(count, what):
    return (f" · couldn't look for {what} in {count} photo{'' if count == 1 else 's'}"
            if count else '')


# --------------------------------------------------------------------------- #
#  CULL
# --------------------------------------------------------------------------- #
def _reading_dates(s):
    """What a step says while it reads when its photos were taken, and how it is stopped."""
    def watch(done, total, photo):
        if s['cancel']:
            _say(s, f"Stopped while reading when the photos were taken, at {done}/{total}")
            raise Stopped
        _say(s, f"Reading when the photos were taken ({done+1}/{total})")
    return watch


def _when_taken(analysis, s):
    """{name: when it was taken, or None} for the photos of a step, so that the page can show
    them in that order. Only the files that the app doesn't know yet are read, and one that is
    out of reach counts as one without a date. Measures and saves nothing."""
    return dates.read(analysis.photos.values(), _reading_dates(s), analysis.at_once)


def _narrow(analysis, s):
    """Leave out the photos outside the range. Returns whether the step can go on."""
    analysis.narrow(_reading_dates(s))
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
            session.read_decisions(store, 'cull')
            if not _narrow(analysis, s):
                return
            clock.measuring()

            def publish():
                photos, count = [], dict.fromkeys(TIERS, 0)
                tiers = analysis.tiers()
                # A photo that the user included is handed on, whatever its tier.
                handed_on = set(decide.kept({name: tier for name, (tier, _) in tiers.items()},
                                            session._included(s['place'])))
                kept = [str(analysis.photos[name].path) for name in tiers if name in handed_on]
                for name, (tier, star) in tiers.items():
                    path = str(analysis.photos[name].path)
                    count[tier] += 1
                    badge, bt = session._badge_for(tier, star)
                    photos.append({'name': name, 'path': path, 'thumb': pictures.thumb_url(path),
                                   'score': f"{analysis.culled[name]['sharpness']:.0f}",
                                   'badge': badge, 'badgeType': bt, 'tier': tier,
                                   'raw': is_raw(path), 'fmt': fmt_of(path), 'heic': is_heif(path),
                                   'kept': name in handed_on, 'rejected': name not in handed_on})
                # Newest-processed first in the live grid (no scrolling to bottom).
                # Only the display order is reversed; `kept` stays in capture order
                # so Dedup/Rank still receive survivors in their natural sequence.
                s['photos'] = photos[::-1]
                s.update(count)
                s['sharp_paths'] = kept   # sharp, soft and included (flows to Dedup/Rank)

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
            session.read_decisions(store, 'dedup')
            if not _narrow(analysis, s):
                return
            clock.measuring()
            hands_on = session._culled_with(analysis)
            names = hands_on(session._included(s['place'])) if hands_on else list(analysis.photos)
            s['from_cull'] = hands_on.keeps if hands_on else None
            # Honor the Cull file-type filter (RAW / JPG / specific format), and
            # collapse RAW+JPG pairs of the same frame (setting in Dedup panel).
            names, _, _ = decide.without_other_types(names, analysis.settings)
            if not names:
                _say(s, ('No images' if settings.type == 'all'
                         else f'No {ftype_label(settings.type)} images to dedup') + _unread(analysis))
                return

            def refresh(final=False):
                # During the live run, cap to the most-recent GRID_CAP so the browser
                # stays responsive. When finished, show ALL survivors so every kept
                # photo can be reviewed (rendered once, with lazy-loading images).
                with session._marks_lock:
                    session.show_dedup(analysis.groups, None if final else GRID_CAP)
                    if final:
                        s['grouping'] = analysis.groups     # for a decision that comes later
                last_refresh[0] = time.time()

            def watch(done, total, photo):
                unique = len(analysis.groups.clusters)
                if s['cancel']:
                    refresh(final=True)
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
            refresh(final=True)                 # Rank adds the photos that are left out
            s['complete'] = True   # full pass finished — survivors safe to chain
            s['progress'] = 100
            # Like Cull, count only what could be measured. Rank gets the others too, and tries again.
            # Each of them still has a card and a group, so the sentence says that too.
            of = len(set(names).difference(analysis.problems))
            unique = len(set(analysis.best()).difference(analysis.problems))
            others = len(analysis.best()) - unique
            _say(s, f"Done in {clock.elapsed()} · {unique} unique of {of} "
                    f"({unique/max(of, 1)*100:.0f}%) · {of - unique} dupes"
                    f"{_unread(analysis)}{_changed(analysis)}{_kept_too(others)}")


# --------------------------------------------------------------------------- #
#  RANK
# --------------------------------------------------------------------------- #
def run_rank(folder, settings, model=None):
    """With the loaded model of faces.CURRENT, it also finds out what People Coverage needs."""
    s, clock = state['rank'], _Clock()
    with _ending('rank'):
        with open_store() as store:
            analysis = Analysis(store, folder, settings)
            session.read_decisions(store, 'rank')
            if not _narrow(analysis, s):
                return
            s['dates'] = _when_taken(analysis, s)
            clock.measuring()
            with session._accepted_lock:
                s.update(photos=analysis.photos, crops=store.crops(folder),
                         brighter=store.brighter(folder), kept=store.kept_as_they_are(folder))
            # Prefer a COMPLETED Dedup on this folder, then a COMPLETED Cull on this
            # folder; otherwise rank the whole folder. Never chain off a partial run,
            # or off a Dedup from before the latest Cull decisions, or with another file type or
            # RAW+JPG setting: what it kept can lack the photos that are asked for now.
            why = session._changed_since_dedup(folder, settings)
            hands_on, stands = session._culled_with(analysis), session._kept_with(analysis)
            if why == '':
                analysis.use_groups(state['dedup']['grouping'])
            included = session._included(s['place'])
            culled = hands_on(included) if hands_on else None

            def take(included):
                """What Rank takes with these included photos, from what Cull and Dedup have
                now: (the names of the photos that can be selected, the reasons of the others,
                the number of pairs, and how many there were before the file type counted)."""
                handed_on = hands_on(included) if hands_on else None
                # An inclusion that changes what Cull hands on outdates the Dedup.
                if why == '' and handed_on == culled:
                    names = stands(included)
                elif handed_on is not None:
                    names = handed_on
                else:
                    names = list(analysis.photos)
                # Honor the Cull file-type filter (RAW / JPG / specific format), and
                # collapse RAW+JPG pairs too (covers ranking straight from Cull/folder).
                return (*decide.without_other_types(names, analysis.settings), len(names))

            def would(included):
                """For session._taken(): the names, and why an included photo is not one."""
                names, reasons, _, _ = take(included)
                could = list(analysis.photos) if hands_on is None else hands_on(included)
                _, filtered, _ = decide.without_other_types(could, analysis.settings)
                return names, {name: filtered.get(name, 'not handed on')
                               for name in set(included).intersection(analysis.photos)
                               if name not in names}

            names, reasons, npairs, before = take(included)
            chain = ('dedup survivors' if why == '' else
                     'sharp photos' if culled is not None else 'all photos')
            if why:
                chain += f' · {why}, run Dedup again to leave out duplicates'
            if settings.type != 'all':
                of_type = before - sum(r == 'other type' for r in reasons.values())
                chain += f' · {ftype_label(settings.type)} only ({of_type} of {before})'
            if npairs:
                chain += f' · {npairs} RAW+JPG pairs → {settings.pairs.upper()}'
            s['taken'] = session._taken(names, would, hands_on.blurry if hands_on else None)
            s['outside'] = set(analysis.outside)
            # Also those whose date could not be read: they are not among the photos any more.
            no_date = set(analysis.problems)
            s['unreadable'] = set(no_date)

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
            s['unreadable'] = no_date | skip.intersection(
                [*analysis.problems, *(state['cull']['unread'] if culled is not None else ())])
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
                can_be_selected = list(analysis.photos if culled is None else culled)
                with session._ignore_lock:
                    ignored = analysis.ignored_faces(faces.CURRENT)
                    s['people'] = {
                        'found': with_photos, 'sharpness': sharpness, 'ignored': ignored,
                        'groups': analysis.groups.keys(included) if analysis.groups else {},
                        'left_out': analysis.left_out(can_be_selected, names, included),
                        # For a mark or an inclusion that is changed later.
                        'left_out_with': lambda marks, included: decide.left_out(
                            analysis.photos, can_be_selected, marks, analysis.settings, names,
                            included)}
                    # So that People shows the same.
                    state['people'].update(found=with_photos, ignored=ignored, dates=s['dates'],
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
def run_people(folder, settings, entry, model):
    """Find the faces in all photos of the folder that are in the range of dates. Uses nothing
    else from the other steps, and changes nothing for them."""
    s, clock, found = state['people'], _Clock(), {}
    with _ending('people'):
        with open_store() as store:
            analysis = Analysis(store, folder, settings)
            session.read_decisions(store, 'people')
            if not _narrow(analysis, s):
                return
            s['dates'] = _when_taken(analysis, s)
            clock.measuring()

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


def delete_people():
    """Delete all face data, of every folder, and also what this program has in memory. Returns the
    answer and its status."""
    with _run_lock:
        if any(state[step]['running'] for step in (*session.STEPS, 'export')):
            return {'error': 'Wait until the current step is done, or stop it first'}, 400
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
        return {'error': f'Not everything could be deleted: {". ".join(problems)}'}, 500
    return {'deleted': deleted, 'damaged': [str(path) for path in damaged_files()]}, 200


# --------------------------------------------------------------------------- #
#  NEXT TO ANY STEP
# --------------------------------------------------------------------------- #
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


def run_export(paths, photo_folder, output, profile, crops, name=None, brighter=None,
               original_names=False):
    """Export photos in the background. Works on its own copy of the ranked list, of the
    accepted crops and of the brighter versions, so new weights or another folder don't
    affect it."""
    s = state['export']

    def on_progress(done, total, name):
        s['progress'] = int(done / total * 100)
        s['status'] = f"Exporting {name} ({done + 1}/{total})"

    try:
        result = export_photos(paths, photo_folder, output, profile,
                               on_progress, lambda: s['cancel'], crops, name, brighter=brighter,
                               original_names=original_names)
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
