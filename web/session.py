"""What the app remembers while it runs, and the rules about it: the fields of each step, what a
step can build on, the selection that Rank and Finish show, and what the user marks, includes,
removes, ignores and accepts. Knows neither the requests nor how a step runs."""

import os
import threading
from pathlib import Path

from curator import coverage, decide, faces, improvements
from curator.brighter import a_little
from curator.decide import weighted_overall
from curator.folders import same_folder
from curator.people import best_first, oldest_first
from curator.pipeline import (SETTINGS, by_choice, changed, defaults, outdated_by, to_apply,
                              with_everyone)
from curator.store import CHOICES, REMOVED, StoreError, open_store

from . import pictures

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


# What _no_search() has for each kind of improvement, by its name.
_SEARCH_OF = {'crops': ('suggested', 'searched'), 'brighter': ('brighter', 'brighter_searched')}


# The complete entry of each step in `state`, as it is before the step has run. A new one each
# time, because the lists and sets in it are changed. `complete` says whether a later step can
# build on the results.

def _new_cull():
    return {**_blank(), 'sharp': 0, 'soft': 0, 'blurry': 0, 'sharp_paths': [], 'unread': [],
            'complete': False}


def _new_dedup():
    """`grouping` has the groups, once Dedup has ended, and `kept_paths` the photos that stand for
    them, with those that the user included. `from_cull` has the paths that Cull handed on when
    Dedup took its photos, or None if it built on no Cull, and `outdated` says whether Cull was
    started again for the folder since then."""
    return {**_blank(), 'groups': 0, 'kept_paths': [], 'grouping': None, 'complete': False,
            'from_cull': None, 'outdated': False}


def _new_rank():
    """`scores` are of the photos that can be in the TOP N, `left_out` of the others. `people` is
    what People Coverage needs, once it is complete, and `covered` the last selection made with
    it. `photos` has each Photo by its name. `crops` and `brighter` have what the user accepted,
    {name: box} and {name: Brighter}, and `kept` the names of the photos that the user keeps as
    they are. `without_dedup` says why Rank didn't build on the last Dedup, or is empty.
    `cull_changed` says whether the user changed since then which photos Cull keeps, `replaced`
    whether Cull or Dedup was started again for the folder since then, and `complete`
    whether all of `scores` are there. `taken` is what _taken() describes, `outside` has the
    names of the photos outside the range of dates, and `unreadable` of those that could not be
    read. `dates` has when each photo was taken, {name: the time or None}."""
    return {**_blank(), 'scores': [], 'left_out': [], 'total': 0, 'people': None, 'covered': None,
            'photos': {}, 'crops': {}, 'brighter': {}, 'kept': set(), 'search': _no_search(),
            'without_dedup': '', 'cull_changed': False, 'replaced': False, 'complete': False,
            'taken': None, 'outside': set(), 'unreadable': set(), 'dates': {}}


def _new_finish():
    return _blank()


def _new_people():
    """`found`: {name: (its Photo, its Faces)}, replaced as a whole when a run ends. `ignored`:
    {name: the numbers of its faces that the user ignores}, too. `dates`: {name: when the photo
    was taken, or None}."""
    return {**_blank(), 'found': {}, 'ignored': {}, 'dates': {}}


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
        # {place: {name: INCLUDED or REMOVED}}, as it is saved, for the folders of the steps. The
        # dictionary of a folder is replaced as a whole, so it can be read without a lock.
        'decided': {},
        # Paths of the photos that were removed in Finish since the ranking was made: nothing
        # takes their place. Replaced as a whole, too.
        'taken_out': frozenset(),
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


def _as_name(folder):
    """A folder's name without what doesn't matter in it, such as a separator at the end, and on
    Windows its case. Follows no link, because it looks at nothing on the disk."""
    return os.path.normcase(os.path.normpath(folder))


def _known_place(folder):
    """Where a folder of this name was when a step was last started for it, or None if none was.
    For a name that nobody checked: on Windows, looking up one such as //server/share would make
    the system contact that computer."""
    return state['places'].get(_as_name(folder)) if folder else None


# --------------------------------------------------------------------------- #
#  CULL, AND WHAT A STEP CAN BUILD ON
# --------------------------------------------------------------------------- #
# Held while Cull reads the marks and publishes its list with them, while Dedup publishes what it
# keeps, and while a mark or a decision about a photo is saved and shown. So no list lacks a mark
# or a decision that was made meanwhile. Only the saved data is used while it is held, and no
# other lock of the page is taken.
_marks_lock = threading.Lock()


def _badge_for(tier, star):
    if tier == 'sharp':
        return 'Sharp', 'good'
    if tier == 'soft':
        return ('Soft ★' if star else 'Soft'), 'soft'
    return 'Blurry', 'bad'


def _is_complete(step, folder):
    s = state[step]
    return s['complete'] and same_folder(s['place'], folder)


def _changed_since_dedup(folder, settings):
    """Why a Rank with these settings can't build on the last Dedup of this folder, for its status.
    '' if it can, and None if there is no such Dedup, or if that kept nothing."""
    dedup = state['dedup']
    if not (_is_complete('dedup', folder) and dedup['kept_paths']):
        return None
    if dedup['outdated'] or _cull_hands_on_others(dedup):   # one note is enough: one Dedup cures both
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


def _outdate_dedup(folder):
    """Cull runs again in this folder, so Rank must not use a Dedup that was based on the Cull
    before."""
    if same_folder(state['dedup']['place'], folder):
        state['dedup']['outdated'] = True


def _cull_hands_on_others(dedup):
    """Whether the Cull that this Dedup built on hands on other photos now, after a mark by hand
    or an inclusion. That can be a Dedup that is still running. A mark or an inclusion that was
    taken back leaves the Dedup as good as it was."""
    cull = state['cull']
    return (dedup['from_cull'] is not None and same_folder(cull['place'], dedup['place'])
            and frozenset(cull['sharp_paths']) != dedup['from_cull'])


def _names_in(analysis, paths):
    """The names of those photos that are still in the folder. The user may have
    moved or deleted some since an earlier step listed them."""
    return [name for name in (Path(p).name for p in paths) if name in analysis.photos]


class _Culled:
    """What Cull hands on, as it was when this was made. Called with the names of the included
    photos, it returns the names of those that it hands on with them. `blurry` has the names of
    its blurry photos, and `keeps` the paths that it handed on then."""

    def __init__(self, analysis, always, blurry, keeps):
        self._analysis, self._always, self.blurry, self.keeps = analysis, always, blurry, keeps

    def __call__(self, included):
        return [name for name in self._analysis.photos
                if name in self._always or name in self.blurry and name in included]


def _culled_with(analysis):
    """What a COMPLETED Cull of this folder hands on, as Cull is now: a _Culled, or None without
    such a Cull. A stopped one, or one of another folder, must not silently shrink the input of
    the next step. A finished one counts even if it left nothing: all blurry."""
    if not _is_complete('cull', analysis.folder):
        return None
    with _marks_lock:
        s = state['cull']
        blurry = frozenset(p['name'] for p in s['photos'] if p['tier'] == 'blurry')
        always = set(_names_in(analysis, s['sharp_paths'])) - blurry
        return _Culled(analysis, always, blurry, frozenset(s['sharp_paths']))


def _kept_with(analysis):
    """A function that says which photos the last Dedup keeps with these included photos."""
    dedup = state['dedup']
    groups = dedup['grouping']
    if groups:
        return lambda included: [name for name in groups.kept(included) if name in analysis.photos]
    names = _names_in(analysis, dedup['kept_paths'])
    return lambda included: names


def ranges(folder):
    """For each step after Cull, the range of dates that its results for the folder of this name are
    from, if it has any, and the range that it would use now, with the step that this one is from.
    Doesn't look the folder up: a link, or another case of the name, is only known once a step was
    started for it."""
    folder, settings = _known_place(folder), state['settings']
    has_results = {'dedup': _is_complete('dedup', folder),
                   'rank': _is_ranked(folder),
                   'people': bool(state['people']['found'])
                   and same_folder(state['people']['place'], folder)}

    def about(step):
        source = range_from(step, folder, settings)
        return {'used': _range_of(step) if has_results[step] else None,
                'next': _range_of(source) if source else None, 'from': source}
    return {step: about(step) for step in has_results}


def set_tier(path, tier):
    """Mark a photo that Cull shows by hand. Returns the answer and its status."""
    with _marks_lock:
        s = state['cull']
        photo = next((p for p in s['photos'] if p['path'] == path), None)
        if not photo:
            return {'error': 'photo not found'}, 404
        try:
            with open_store() as store:
                store.set_mark(path, tier)
                marks = store.marks(s['src_folder'])
        except StoreError as e:
            return {'error': str(e)}, 500
        included = _included(s['place'])
        known = state['rank']['people']
        was_ranked = same_folder(state['rank']['place'], s['place'])
        if known and was_ranked:
            # People Coverage follows the marks at once, also before Rank runs again.
            known['left_out'] = known['left_out_with'](marks, included)
        badge, bt = _badge_for(tier, False)
        photo.update({'tier': tier, 'badge': badge, 'badgeType': bt})
        now_kept = decide.kept({photo['name']: tier}, included) != []
        if _keep_in_cull(photo, now_kept) and was_ranked:
            state['rank']['cull_changed'] = True
        s['sharp'] = sum(1 for p in s['photos'] if p['tier'] == 'sharp')
        s['soft'] = sum(1 for p in s['photos'] if p['tier'] == 'soft')
        s['blurry'] = sum(1 for p in s['photos'] if p['tier'] == 'blurry')
        return {'ok': True, 'tier': tier, 'kept': now_kept, 'badge': badge, 'badgeType': bt,
                'sharp': s['sharp'], 'soft': s['soft'], 'blurry': s['blurry']}, 200


def _keep_in_cull(photo, now_kept):
    """Let Cull hand this photo of its list on, or no longer. Returns whether that changed what
    it hands on. Call it with _marks_lock held."""
    s = state['cull']
    if now_kept == photo['kept']:
        return False
    photo.update(kept=now_kept, rejected=not now_kept)
    # A new list: who compares it with what a Dedup was made from takes no lock.
    s['sharp_paths'] = ([path for path in s['sharp_paths'] if path != photo['path']]
                        + [photo['path']] * now_kept)
    return True


# --------------------------------------------------------------------------- #
#  WHAT THE USER DECIDED ABOUT A PHOTO
# --------------------------------------------------------------------------- #
def _decided(place):
    """{name: INCLUDED or REMOVED} for the photos of the folder at this place, as it is saved."""
    return state['decided'].get(place) or {}


def _included(place):
    """The names of the photos of this folder that the user included."""
    return by_choice(_decided(place))[0]


def read_decisions(store, step):
    """Take from the saved data what the user decided about the photos of a step's folder. Each
    step does that when it starts: the decisions can be from before the app was started."""
    s = state[step]
    with _marks_lock:
        state['decided'][s['place']] = store.decisions(s['src_folder'])


def decisions_for(step):
    """For the page: the paths of the photos that the user included, and of those that the user
    removed, in the folder of a step's results."""
    s = state[step]
    folder = s['src_folder']
    return {choice: sorted(str(Path(folder) / name) for name in names) if folder else []
            for choice, names in zip(CHOICES, by_choice(_decided(s['place'])))}


def _holds(step, name):
    """Whether a step has a photo of this name in its results."""
    s = state[step]
    if step == 'rank':
        return name in s['photos']
    if step == 'people':
        return name in s['found']
    if step == 'dedup' and s['grouping']:
        return name in s['grouping'].group_of
    return any(p['name'] == name for p in s['photos'])


def _holding(path):
    """The steps that have the photo at this path in their results: those that have it under
    this path, and those that have its folder under another name, such as a link. So a decision
    that is made in one step reaches the others. Only folders that a step was started for are
    looked up, never the path of the request."""
    if not isinstance(path, str) or not path:
        return []
    name = Path(path).name
    steps = [step for step in ('cull', 'dedup', 'rank', 'people')
             if state[step]['src_folder'] and _holds(step, name)]
    places = [state[step]['place'] for step in steps
              if str(Path(state[step]['src_folder']) / name) == path]
    return [step for step in steps
            if any(same_folder(state[step]['place'], place) for place in places)]


def decide_about(path, choice, in_finish=False):
    """Include or remove the photo at this path, or with None take both back. Only for a photo
    that a step has in its results. A photo that is removed `in_finish` leaves a gap in the
    selection until Rank runs again. Nothing is measured: what the steps hold follows as far as
    it can. Returns the answer and its status."""
    with _marks_lock:
        holding = _holding(path)
        if not holding:
            return {'error': 'Photo Curator no longer has this photo. '
                             'Please run this step again'}, 404
        # Once, before the saved data is used: that can take a while, and a step that starts
        # meanwhile empties its entry without this lock.
        name, ranked = Path(path).name, state['rank']
        where = {step: (state[step]['place'], state[step]['src_folder']) for step in holding}
        known, marks = ranked['people'] if 'rank' in holding else None, None
        try:
            with open_store() as store:
                store.set_decision(path, choice)
                for place, folder in where.values():
                    state['decided'][place] = store.decisions(folder)
                if known:
                    marks = store.marks(where['rank'][1])
        except StoreError as e:
            return {'error': str(e)}, 500
        saved = _decided(where[holding[0]][0]).get(name)
        if 'rank' in holding:
            own, gap = str(Path(where['rank'][1]) / name), set(state['taken_out'])
            if saved == REMOVED and in_finish:
                gap.add(own)
            elif saved != REMOVED:
                gap.discard(own)
            state['taken_out'] = frozenset(gap)
        s = state['cull']
        photo = next((p for p in s['photos'] if p['name'] == name), None)
        if 'cull' in holding and photo and s['place'] == where['cull'][0]:
            _keep_in_cull(photo, decide.kept({name: photo['tier']}, _included(s['place'])) != [])
            # A tier that was set by hand since Rank started didn't count while the photo was
            # included, so nothing said that the ranking is from before. If it counts now, Cull
            # hands on another photo than Rank knows of.
            taken = ranked['taken']
            if taken and taken['blurry'] is not None and same_folder(ranked['place'], s['place']):
                for_rank = name not in taken['blurry'] or name in _included(s['place'])
                if for_rank != photo['kept']:
                    ranked['cull_changed'] = True
        s = state['dedup']
        if ('dedup' in holding and s['grouping'] and not s['running']
                and s['place'] == where['dedup'][0]):
            show_dedup(s['grouping'])
        if marks is not None:
            # People Coverage follows at once, as after a mark by hand.
            known['left_out'] = known['left_out_with'](marks, _included(where['rank'][0]))
    return {'ok': True}, 200


def restore_removed():
    """No photo of the ranked folder is removed any more. Returns the answer and its status."""
    with _marks_lock:
        s = state['rank']
        if not s['src_folder']:
            return {'error': 'Rank a folder first'}, 400
        try:
            with open_store() as store:
                store.restore(s['src_folder'])
                state['decided'][s['place']] = store.decisions(s['src_folder'])
        except StoreError as e:
            return {'error': str(e)}, 500
        state['taken_out'] = frozenset()
    return {'ok': True}, 200


def show_dedup(groups, cap=None):
    """Publish what Dedup keeps of these groups, with the photos that the user included: a card
    for each photo that stands for a group, the newest group first, and the paths of all of them
    for the next step. With `cap`, while Dedup runs, only the cards of the last groups: the
    browser gets slow with thousands of them. Call it with _marks_lock held."""
    s = state['dedup']
    included = _included(s['place'])
    clusters = [c for c in groups.clusters if not c.left_out]

    def path_of(name):
        return str(Path(s['src_folder']) / name)
    # Each card knows how many frames collapsed into it → "Best of N".
    s['photos'] = [{'name': name, 'path': path_of(name), 'thumb': pictures.thumb_url(path_of(name)),
                    'score': f"{groups.sharpness[name]:.0f}", 'group': groups.size(c),
                    'badge': 'KEPT', 'badgeType': 'good', 'kept': True}
                   for c in reversed(clusters[-cap:] if cap else clusters)
                   for name in groups.standing(c, included)]
    s['groups'] = len(clusters)
    if not cap:
        s['kept_paths'] = [path_of(name) for name in groups.kept(included)]


# --------------------------------------------------------------------------- #
#  THE RANKING, FOR RANK AND FINISH
# --------------------------------------------------------------------------- #
# Held while the last ranking is read, and while Rank empties it to start again. So a request
# never gets a part of the old ranking and a part of the empty one. No other lock is taken
# while it is held.
_ranking_lock = threading.Lock()


def _decided_for_ranking():
    """What the selection follows: (the names of the included photos, of the removed ones that
    something takes the place of, and the paths of those that leave a gap). Read once for a
    selection, because another request can change all three."""
    included, removed = by_choice(_decided(state['rank']['place']))
    gap = frozenset(path for path in state['taken_out'] if Path(path).name in removed)
    return included, removed.difference(Path(path).name for path in gap), gap


def with_people(topn, settings, included=None, removed=None):
    """(what the selection is made from, and what with_everyone() returns) with People
    Coverage, or None if it is off or Rank hasn't looked for everyone yet. The page asks often, so
    the last result is kept until something changes. `included` and `removed` are the first two
    of _decided_for_ranking(), if the caller has read them."""
    s = state['rank']
    known = s['people']
    if not settings.people_coverage or not known:
        return None
    if included is None:
        included, removed, _ = _decided_for_ranking()
    made_from = (known, topn, settings.people_coverage, settings.alike, known['left_out'],
                 settings.weights, known['ignored'], frozenset(included), frozenset(removed))
    last = s['covered']
    if last and last[0][0] is known and last[0][1:] == made_from[1:]:
        return last
    s['covered'] = result = (made_from, *with_everyone(
        s['scores'], s['left_out'], settings.weights, topn, settings.people_coverage,
        known['groups'], known['left_out'],
        {name: those for name, (_, those) in known['found'].items()}, known['sharpness'],
        settings.alike, known['ignored'], included, removed))
    return result


def _selection(topn, settings):
    """(the scores of the selected photos, best first, what with_people() returns, and how many
    of them are included if that is more than `topn`, or else None)."""
    ranked = state['rank']
    included, removed, gap = _decided_for_ranking()
    covered = with_people(topn, settings, included, removed)
    if covered:
        by_name = {s.filename: s for s in ranked['scores'] + ranked['left_out']}
        top = [by_name[name] for name in covered[1].selected]
    else:
        top = decide.chosen([s for s in ranked['scores'] if s.filename not in removed],
                            settings.weights, topn, included)
    mine = sum(s.filename in included for s in top)
    return [s for s in top if s.path not in gap], covered, mine if mine > topn else None


def build_topn(topn=None, settings=None, more=None):
    """The cards of the selected photos, best first. If `more` is a dictionary, it gets what the
    ranking says besides."""
    settings = settings or state['settings']
    topn, weights = topn or settings.top, settings.weights
    top, covered, only_included = _selection(topn, settings)
    if more is not None:
        more['only_included'] = only_included
    out, dates = [], state['rank']['dates']
    for rank, s in enumerate(top, 1):
        ov = weighted_overall(s, weights)
        out.append({
            'name': s.filename, 'path': s.path, 'thumb': pictures.thumb_url(s.path),
            'taken': dates.get(s.filename),  # for the order by date, which Finish can show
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
    result = result.without({Path(path).name for path in _decided_for_ranking()[2]})

    def as_json(person, reason):
        face = max(person, key=lambda f: known['sharpness'].get(f.photo, {f.number: 0})[
            f.number])
        photo, _ = known['found'][face.photo]
        return {'name': photo.name, 'path': str(photo.path),
                'thumb': pictures._face_url(photo, face.number), 'reason': reason}
    return {'applied': True, 'people': result.people, 'covered': result.covered,
            'reached': result.reached, 'each': result.each,
            'missing': [as_json(people[person], WHY_MISSING[reason])
                        for person, reason in sorted(result.missing.items())],
            'ignored': [as_json(person, 'Ignored') for person in ignored]}


def improvements_of(name, settings):
    """For the page: the crops and the brighter version of a ranked photo, and a thumbnail
    with everything that was accepted. Without any, there is nothing to say."""
    s = state['rank']
    result = {**crops_of(name, settings), **brighter_of(name, settings)}
    if name in s['crops'] or name in s['brighter']:
        result['accepted_thumb'] = pictures._crop_url(s['photos'][name], 'used', _used_box(name),
                                                      s['brighter'].get(name))
    return result


def brighter_of(name, settings):
    s = state['rank']
    accepted = s['brighter'].get(name)
    suggested = s['search']['brighter'].get(name) if settings.suggest_brighter else None
    if not accepted and not suggested:
        return {}
    photo, box = s['photos'][name], _used_box(name)
    those = [{'kind': kind, 'image': pictures._brighter_url(photo, kind, box, how),
              'accepted': how == accepted}
             for kind, how in _brighter_versions(suggested).items()]
    if accepted and not any(v['accepted'] for v in those):
        # From before the rules or the switch were changed. It stays as it is.
        those.append({'kind': 'accepted', 'accepted': True,
                      'image': pictures._brighter_url(photo, 'accepted', box, accepted)})
    return {'brighter': {'accepted': bool(accepted), 'kept': name in s['kept'],
                         'before': pictures._brighter_url(photo, 'before', box, None),
                         'versions': those}}


def crops_of(name, settings):
    s = state['rank']
    accepted = s['crops'].get(name)
    suggested = s['search']['suggested'].get(name, []) if settings.suggest_crops else []
    if not accepted and not suggested:
        return {}
    photo, how = s['photos'][name], s['brighter'].get(name)
    those = [{'kind': c.kind, 'zoom': c.zoom,
              'image': pictures._crop_url(photo, c.kind, c.box, how), 'accepted': c.box == accepted}
             for c in suggested]
    if accepted and not any(c['accepted'] for c in those):
        # From before the rules, the models or the switch were changed.
        those.append({'kind': 'accepted', 'zoom': None, 'accepted': True,
                      'image': pictures._crop_url(photo, 'accepted', accepted, how)})
    return {'crops': those, 'cropped': bool(accepted),
            'whole': pictures._crop_url(photo, 'whole', WHOLE, how)}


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


# Why an included photo is not selected, for the page.
NOT_SELECTED = {'other date': 'outside the dates', 'other type': 'another file type',
                'pair': 'the other half of its RAW+JPG pair is used',
                'unreadable': "couldn't be read",
                'not handed on': 'not in the results that Rank built on'}


def _taken(names, would, blurry=None):
    """What Rank remembers about the photos that it took as those that can be selected, with
    these `names`: `would(included)` returns (the names that it would take with these included
    photos, {name: why an included photo is not among them}), from what Cull and Dedup had when
    Rank started. So the page can say at once what an inclusion changes, without measuring.
    `blurry` has the names of the photos that were blurry for Cull then, or None without a Cull."""
    return {'names': frozenset(names), 'would': would, 'blurry': blurry, 'last': None}


def _with_included():
    """(whether Rank would take other photos with the photos that are included now, and the
    included photos that it can't select, each with the reason)."""
    s = state['rank']
    taken = s['taken']
    if not taken or not ranked_folder():
        return False, []
    included = frozenset(_included(s['place']))
    last = taken['last']
    if not last or last[0] != included:
        names, reasons = taken['would'](included)
        last = taken['last'] = (included, frozenset(names) != taken['names'], reasons)
    _, changed, reasons = last
    out = []
    for name in sorted(included):
        reason = ('other date' if name in s['outside'] else reasons.get(name)
                  or ('unreadable' if name in s['unreadable'] else None))
        if reason and (name in s['outside'] or name in s['photos'] or name in s['unreadable']):
            out.append({'name': name, 'reason': NOT_SELECTED[reason]})
    return changed, out


def ranking():
    """What Rank and Finish show."""
    with _ranking_lock:
        settings = state['settings']         # once: another request can replace it meanwhile
        more = {}
        photos = build_topn(settings=settings, more=more)
        ranked = state['rank']
        _, removed = by_choice(_decided(ranked['place']))
        if not ranked_folder():
            removed = set()
        changed, out = _with_included()
        # A photo that is gone from the folder can't come back, so it doesn't count.
        here = [name for name in removed if name in ranked['photos'] or name in ranked['outside']
                or name in ranked['unreadable']]
        return {'folder': ranked_folder(), 'photos': photos, 'coverage': who_appears(settings),
                'range': _range_of('rank'), 'decisions': decisions_for('rank'),
                'removed': len(here),
                'all_removed': not photos and any(x.filename in removed for x in ranked['scores']),
                'taken_out': len(_decided_for_ranking()[2]),
                'included_changed': changed, 'included_out': out, **more,
                'cull_changed': ranked['cull_changed'],
                'without_dedup': ranked['without_dedup'], 'only_scored': only_scored(),
                **suggestions([p['name'] for p in photos], settings)}


def face_order():
    """{name: its weighted score} for the photos of the folder that People shows, if that is the
    ranked one: People shows the faces of the best photos first."""
    s = state['rank']
    if not _is_ranked(state['people']['place']):
        return {}
    weights = state['settings'].weights
    return {x.filename: weighted_overall(x, weights) for x in s['scores'] + s['left_out']}


# The orders that the faces of a person can be shown in.
ORDERS = ('rank', 'date')


def in_order(order, *groups):
    """(each of these groups of people with the faces of every person in an order, which order
    that is, and whether the folder that People shows is ranked). With the order 'rank', the
    faces of the best photos come first. Without a ranking there is no such order, so then, and
    with 'date', the faces of the oldest photos do."""
    scores = face_order()
    if order == 'rank' and scores:
        return [best_first(people, scores) for people in groups], 'rank', True
    dates = state['people']['dates']
    return [oldest_first(people, dates) for people in groups], 'date', bool(scores)


def to_export(topn):
    """(the folder that was ranked, the paths of its TOP N, the crops to apply, and the brighter
    versions to apply)."""
    # Together, or a Rank of another folder that starts now could write that one's photos into
    # the folder that they are in: the output is checked against the folder that is read here.
    with _ranking_lock:
        ranked = state['rank']
        folder = ranked['src_folder']      # state['folder'] follows Browse
        paths = [item['path'] for item in build_topn(topn=topn)]
        crops = to_apply(ranked['photos'], ranked['crops'])
        light = to_apply(ranked['photos'], ranked['brighter'])
    return folder, paths, crops, light


def finish_problem(folder, settings):
    """Why improvements can't be looked for in the photos of this folder now, or None."""
    if not _is_ranked(folder):
        return 'Rank this folder first'
    if not improvements.asked_for(settings):
        return 'Switch on what Photo Curator should look for'
    return None


# --------------------------------------------------------------------------- #
#  PEOPLE
# --------------------------------------------------------------------------- #
# Held while the marks of ignored faces are changed or read again, so that a slower request
# doesn't bring back what a faster one has changed.
_ignore_lock = threading.Lock()


# The faces of a photo are asked for all at once. Also held while they are deleted.
_face_lock = threading.Lock()


def face_file(path, number, size=160):
    """A thumbnail of a face that People or Rank found in the photo, or None. The first
    request for a photo makes those of all its faces, because decoding is slow."""
    with _face_lock:
        photo, those = _found_faces(path, number)
        return pictures._face_file(photo, those, number, size) if photo else None


def _found_faces(path, number):
    """(the Photo at this path, its Faces) as People or Rank found them, if one of them has this
    number, or (None, [])."""
    for found in (state['people']['found'], (state['rank']['people'] or {}).get('found', {})):
        photo, those = found.get(Path(path).name, (None, []))
        if 0 <= number < len(those) and str(photo.path) == path:
            return photo, those
    return None, []


def _known_face(face):
    """(its Photo, its number) of a face in the People view that a request names, or None."""
    face = face if isinstance(face, dict) else {}
    path, number = face.get('path'), face.get('number')
    if not isinstance(path, str) or type(number) is not int:
        return None
    photo, those = state['people']['found'].get(Path(path).name, (None, []))
    return (photo, number) if 0 <= number < len(those) and str(photo.path) == path else None


def ignore_faces(asked, ignored):
    """Ignore the faces that were `asked` for, or no longer. Returns the answer and its status."""
    entry = faces.CURRENT
    try:
        with _ignore_lock, open_store() as store:
            those = [_known_face(face) for face in asked]
            if None in those:
                return {'error': 'Photo Curator no longer has these faces. '
                                 'Please run People again'}, 404
            store.set_ignored(those, entry.step, entry.version, ignored)
            # The selection follows at once. Each has its own folder: they can differ.
            for known, folder in ((state['people'], state['people']['src_folder']),
                                  (state['rank']['people'], state['rank']['src_folder'])):
                if known:
                    known['ignored'] = store.ignored_faces(folder, entry.step, entry.version)
    except StoreError as e:
        return {'error': str(e)}, 500
    return {'ok': True}, 200


# --------------------------------------------------------------------------- #
#  CROPS AND BRIGHTER VERSIONS
# --------------------------------------------------------------------------- #
# Held while what the user accepted is changed or read again.
_accepted_lock = threading.Lock()


WHOLE = (0.0, 0.0, 1.0, 1.0)


def _used_box(name):
    return state['rank']['crops'].get(name, WHOLE)


def _brighter_versions(how):
    """{kind: its Brighter} that the user can choose from, if `how` is suggested."""
    return {'little': a_little(how), 'full': how} if how else {}


def _suggested_brighter(name):
    return _brighter_versions(state['rank']['search']['brighter'].get(name))


def _suggested_box(photo, kind):
    return next((c.box for c in state['rank']['search']['suggested'].get(photo.name, [])
                 if c.kind == kind), None)


def accept_brighter(photo, kind):
    """Accept the brighter version of this `kind` that is suggested for a ranked photo, or with None
    keep the photo as it is. Returns the answer and its status."""
    s = state['rank']
    try:
        with _accepted_lock, open_store() as store:
            suggested = _suggested_brighter(photo.name)
            how = suggested.get(kind)
            if not (how or kind is None and (suggested or photo.name in s['brighter'])):
                return {'error': 'Photo Curator no longer has this suggestion. '
                                 'Please look for brighter versions again'}, 404
            store.set_brighter(photo, how)
            s['brighter'] = store.brighter(s['src_folder'])
            s['kept'] = store.kept_as_they_are(s['src_folder'])
    except StoreError as e:
        return {'error': str(e)}, 500
    return {'ok': True, **ranking()}, 200


def accept_crop(photo, kind):
    """Accept the crop of this `kind` that is suggested for a ranked photo, or with None use the
    whole photo again. Returns the answer and its status."""
    box = kind and _suggested_box(photo, kind)
    if kind and not box:
        return {'error': 'Photo Curator no longer has this suggestion. '
                         'Please look for crops again'}, 404
    s = state['rank']
    try:
        with _accepted_lock, open_store() as store:
            store.set_crop(photo, box)
            s['crops'] = store.crops(s['src_folder'])
    except StoreError as e:
        return {'error': str(e)}, 500
    return {'ok': True, **ranking()}, 200


# --------------------------------------------------------------------------- #
#  THE SETTINGS
# --------------------------------------------------------------------------- #
def _take_options(data):
    """The settings that the app would have with those in the request: (they, None), or (None, why
    one can't be used). Changes nothing."""
    return changed(state['settings'], data)


def _options():
    """The settings that the app holds, with the names that a request has for them."""
    held = state['settings']
    return {setting.in_request: getattr(held, name) for name, setting in SETTINGS.items()}
