"""The Flask app of the page: its port, which requests it accepts, which photos it serves, and the
routes. A route checks the request, calls one of the other modules and answers."""

import os
import logging
import mimetypes
import threading
from pathlib import Path
from dataclasses import asdict

from flask import (Flask, render_template, request, jsonify, make_response, send_file,
                   abort)

from curator import export, faces, improvements, models
from curator.export import PROFILES, dated_name, output_problem
from curator.folders import IMG_EXTS, folder_problem
from curator.images import HAS_HEIF, HAS_RAWPY, needs_jpeg_preview
from curator.people import everyone, without_ignored
from curator.pipeline import described
from curator.store import CHOICES, TIERS, StoreError, open_store

from . import pictures, session, steps, system
from .session import state

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)                        # it finds templates/ and static/ next to this file

# On Windows, Python takes these types from the registry, where another program can have changed
# them. With `nosniff`, below, the browser refuses a script or a stylesheet of a wrong type.
mimetypes.add_type('text/javascript', '.js')
mimetypes.add_type('text/css', '.css')

# macOS reserves port 5000 for the AirPlay Receiver (returns HTTP 403).
# Default to 5018 ('50mm f/1.8'). Override with PHOTOCURATOR_PORT if needed.
PORT = int(os.environ.get('PHOTOCURATOR_PORT', '5018'))

# Addresses we accept in the header Host. A DNS-rebinding attacker's page reaches us
# with the attacker's domain in the Host header, not one of these, so it's rejected.
_OWN_PAGE = {f'127.0.0.1:{PORT}', f'localhost:{PORT}'}
_ALLOWED_HOSTS = _OWN_PAGE | {'127.0.0.1', 'localhost'}
# Addresses we accept in the header Origin: only our own page. A browser leaves out the
# port there if it is 80, so an address without a port is another program's page,
# unless the app itself has port 80.
_ALLOWED_ORIGINS = _ALLOWED_HOSTS if PORT == 80 else _OWN_PAGE


@app.before_request
def _guard_request():
    """Block requests forged by a malicious web page (DNS rebinding / CSRF).

    A page on some other site, or one that another program serves on this
    computer, can make the browser fire requests at 127.0.0.1, but it cannot
    forge the Host header (the browser sets it from the rebound hostname) nor
    the Origin. We reject anything whose Host isn't our loopback address, or
    whose Origin, if there is one, isn't http:// and our address with our port."""
    host = (request.host or '').lower()
    if host not in _ALLOWED_HOSTS:
        abort(403)
    origin = request.headers.get('Origin')
    # Such as http://127.0.0.1:5018. It has no path, and `null` has neither scheme nor address.
    if origin:
        scheme, _, address = origin.lower().partition('://')
        if scheme != 'http' or address not in _ALLOWED_ORIGINS:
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


def _photo_path(data):
    """The `path` in a request, which can be missing. One that is no text ends the request with
    400."""
    path = data.get('path')
    if path is not None and not isinstance(path, str):
        abort(make_response({'error': 'The path of a photo must be text'}, 400))
    return path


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


_dates_lock = threading.Lock()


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
    threading.Thread(target=steps.run_dates, args=(s, folder), daemon=True).start()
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
        steps.start_step(step, folder, data)
    except steps.Refused as e:
        return jsonify(e.answer), e.status
    return jsonify({'ok': True})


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
                          decisions=session.decisions_for(step),
                          stats={'images': len(s['photos']), 'sharp': s['sharp'],
                                 'soft': s['soft'], 'blurry': s['blurry']})
        elif step == 'dedup':
            answer.update(photos=s['photos'], range=session._range_of(step),
                          decisions=session.decisions_for(step),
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
    problem, can_install = steps.people_problem() or (None, False)
    answer = {'problem': problem, 'can_install': can_install}
    if can_install:
        answer.update(folder=str(models.models_folder()), files=[
            {'name': f.name, 'title': f.title, 'size': models.megabytes(f.size),
             'licence': f.licence, 'host': f.host, 'url': f.url}
            for f in models.missing(faces.CURRENT)])
    return jsonify(answer)


_install_lock = threading.Lock()  # two requests at once start one download


@app.route('/api/install/people', methods=['POST'])
def api_install_people():
    """Start the download, or join the one that is running. Nothing in the request matters:
    what is downloaded, and from where, is fixed in the code."""
    s = state['install']
    with _install_lock:
        if not s['running']:
            problem = steps.people_problem()
            if problem and not problem[1]:
                return jsonify({'error': problem[0]}), 400
            s.update(running=True, cancel=False, progress=0, status='Connecting…', error=None)
            threading.Thread(target=steps.run_install, daemon=True).start()
    return jsonify({'ok': True})


@app.route('/api/people')
def api_people():
    """The people in the photos of the last run, with how `alike` their faces must
    be, and separately those whom the user ignores. With the `order` "rank", each person's
    faces from the best photos come first, if the folder is ranked. With "date", and without
    a ranking, those from the oldest photos do. The answer says which order it is, and whether
    the folder is ranked. Only compares what is in memory, so the page can ask whenever that
    changes."""
    entry = faces.CURRENT
    alike = request.args.get('alike', entry.alike, type=float)
    _, problem = session._take_options({'alike': alike})
    if problem:
        return jsonify({'error': problem}), 400
    order = request.args.get('order', session.ORDERS[0])
    if order not in session.ORDERS:
        return jsonify({'error': 'The order is by rank or by date'}), 400
    found, marks = state['people']['found'], state['people']['ignored']
    people, partly, small = everyone({name: those for name, (_, those) in found.items()},
                                     alike, entry.smallest)
    (people, ignored), order, ranked = session.in_order(order, *without_ignored(people, marks))

    def as_json(sample):
        photo, _ = found[sample.photo]
        return {'name': photo.name, 'path': str(photo.path), 'number': sample.number,
                'ignored': sample.number in marks.get(sample.photo, ()),
                'thumb': pictures._face_url(photo, sample.number)}
    return jsonify({'people': [[as_json(s) for s in person] for person in people],
                    'ignored': [[as_json(s) for s in person] for person in ignored],
                    'partly': [as_json(s) for s in partly],
                    'small': [as_json(s) for s in small],
                    'order': order, 'ranked': ranked,
                    'decisions': session.decisions_for('people')})


@app.route('/api/people/ignore', methods=['POST'])
def api_ignore_people():
    """Ignore `faces` that the People view shows, or no longer. The page names the faces
    and not a person, because the slider can have changed who is a person meanwhile."""
    data = _request_body()
    asked, ignored = data.get('faces'), data.get('ignored')
    if not isinstance(asked, list) or not asked or not isinstance(ignored, bool):
        return jsonify({'error': 'Say which faces, and whether to ignore them'}), 400
    answer, status = session.ignore_faces(asked, ignored)
    return jsonify(answer), status


@app.route('/api/people/delete', methods=['POST'])
def api_delete_people():
    """Delete all face data, of every folder, and also what this program has in memory. Like
    `models remove people`, but the model file stays, because it isn't personal."""
    answer, status = steps.delete_people()
    return jsonify(answer), status


@app.route('/api/crops/problems')
def api_crop_problems():
    return jsonify({'problems': steps.suggestion_problems(*improvements.CROPS.entries())})


@app.route('/api/brighter/problems')
def api_brighter_problems():
    return jsonify({'problems': steps.suggestion_problems(*improvements.BRIGHTER.entries())})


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
        steps._put_options(_request_body())
    except steps.Refused as e:
        return jsonify(e.answer), e.status
    return jsonify({'ok': True, 'options': session._options(), **session.ranking()})


@app.route('/api/decision', methods=['POST'])
def api_decision():
    """Include or remove the photo at `path`, or with the `choice` null neither, and answer with
    the ranking. The decision is saved for the photo's folder. A removal that names the `step`
    Finish leaves a gap in the selection: in Rank, which is about the best N photos, the next
    one takes the place. With `restore` and nothing else, no photo of the ranked folder is
    removed any more."""
    data = _request_body()
    if data == {'restore': True}:
        answer, status = session.restore_removed()
    elif (set(data) - {'step'} != {'path', 'choice'} or not isinstance(data['path'], str)
            or not (data['choice'] is None or data['choice'] in CHOICES)
            or data.get('step') not in (None, *session.STEPS)):
        return jsonify({'error': 'Say which photo, and whether it is included, removed or '
                                 'neither'}), 400
    else:
        answer, status = session.decide_about(data['path'], data['choice'],
                                              in_finish=data.get('step') == 'finish')
    if status != 200:
        return jsonify(answer), status
    return jsonify({'ok': True, **session.ranking()})


@app.route('/api/toggle-status', methods=['POST'])
def api_toggle_status():
    """Manually set a photo's tier (client cycles Sharp→Soft→Blurry). Only a
    label, which later Cull runs keep: the file stays where it is."""
    data = _request_body()
    path = _photo_path(data)
    tier = data.get('tier', 'sharp')
    if tier not in TIERS:
        tier = 'sharp'
    answer, status = session.set_tier(path, tier)
    return jsonify(answer), status


# --------------------------------------------------------------------------- #
#  EXPORT
# --------------------------------------------------------------------------- #
_export_lock = threading.Lock()     # two requests at once must not both start


@app.route('/api/export', methods=['POST'])
def api_export():
    """Start exporting the TOP N as ranked now, with a profile, to a new folder
    in the output folder. Without one, that is a folder with today's date in the downloads.
    With `original_names`, the files have the names of the photos, without the rank."""
    data = _request_body()
    profile = data.get('profile')
    profile = PROFILES.get(profile) if isinstance(profile, str) else None
    if not profile:
        return jsonify({'error': 'Unknown export profile'}), 400
    # Only TOP N is asked for here: the selection is made with the held settings. An export doesn't
    # change what the app holds.
    settings, problem = session._take_options({k: v for k, v in data.items() if k == 'topn'})
    if problem:
        return jsonify({'error': problem}), 400
    original_names = data.get('original_names', False)
    if not isinstance(original_names, bool):
        return jsonify({'error': 'original_names must be true or false'}), 400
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
    threading.Thread(target=steps.run_export,
                     args=(paths, folder, output, profile, crops, name, light, original_names),
                     daemon=True).start()
    return jsonify({'ok': True})
