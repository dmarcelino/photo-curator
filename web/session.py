"""What the app remembers while it runs, and the rules about it: the fields of each step, what a
step can build on, the selection that Rank and Finish show, and what the user marks, ignores and
accepts. Knows neither the requests nor how a step runs."""

import os
import threading
from pathlib import Path

from curator import coverage, decide, faces, improvements
from curator.brighter import a_little
from curator.decide import weighted_overall
from curator.folders import same_folder
from curator.pipeline import SETTINGS, changed, defaults, outdated_by, to_apply, with_everyone
from curator.store import StoreError, open_store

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
# Held while Cull reads the marks and publishes its list with them, and while a mark is saved and
# shown. So the list never lacks a mark that was made meanwhile. Only the saved data is used while
# it is held, and no other lock of the page is taken.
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
        return {'ok': True, 'tier': tier, 'kept': now_kept, 'badge': badge, 'badgeType': bt,
                'sharp': s['sharp'], 'soft': s['soft'], 'blurry': s['blurry']}, 200


def show_dedup(groups, cap=None):
    """Publish what Dedup keeps of these groups: a card for the best photo of each group, the
    newest group first. With `cap`, while Dedup runs, only the cards of the last groups: the
    browser gets slow with thousands of them."""
    s = state['dedup']
    clusters = groups.clusters

    def path_of(name):
        return str(Path(s['src_folder']) / name)
    # Each card knows how many frames collapsed into it → "Best of N".
    s['photos'] = [{'name': c.best, 'path': path_of(c.best),
                    'thumb': pictures.thumb_url(path_of(c.best)),
                    'score': f"{c.sharpness:.0f}", 'group': len(c.members),
                    'badge': 'KEPT', 'badgeType': 'good', 'kept': True}
                   for c in reversed(clusters[-cap:] if cap else clusters)]
    s['groups'] = len(clusters)


# --------------------------------------------------------------------------- #
#  THE RANKING, FOR RANK AND FINISH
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
            'name': s.filename, 'path': s.path, 'thumb': pictures.thumb_url(s.path),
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
                'thumb': pictures._face_url(photo, face.number), 'reason': reason}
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


def face_order():
    """{name: its weighted score} for the photos of the folder that People shows, if that is the
    ranked one: People shows the faces of the best photos first."""
    s = state['rank']
    if not _is_ranked(state['people']['place']):
        return {}
    weights = state['settings'].weights
    return {x.filename: weighted_overall(x, weights) for x in s['scores'] + s['left_out']}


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
