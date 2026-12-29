"""The command line: `python -m curator run PHOTOS`, `doctor` and `models`.

The result goes to the standard output, everything else to the standard error
output, so scripts can read the one without the other.
"""

import argparse
import json
import logging
import os
import platform
import shutil
import signal
import sys
import time
from collections import Counter
from dataclasses import asdict

from . import __version__, bodies, faces, folders, images, models
from .decide import weighted_overall
from .export import PROFILES, export_photos, output_problem
from .folders import folder_problem
from .models import ModelError
from .pipeline import DEFAULT_WEIGHTS, Settings, run
from .store import FILE_NAME, StoreError, data_folder, notice, open_store
from .workers import Stopped

OK, FAILED, MISUSED, INCOMPLETE, INTERRUPTED = 0, 1, 2, 3, 130

# What the page's controls allow.
STRICTNESS, SIMILARITY, WEIGHT, TOP = (0.6, 1.6), (0.5, 0.95), (0, 50), (1, 500)

STEPS = {'cull': 'Culling', 'dedup': 'Finding duplicates', 'rank': 'Ranking',
         'others': 'Scoring the photos that are left out', 'faces': 'Looking for faces',
         'sharpness': 'Checking how sharp the faces are', 'bodies': 'Looking for whole bodies',
         'export': 'Exporting'}

CONTINUES = 'Everything that was measured is saved: run the same command again to continue.'


def printable(text):
    """`text` without anything that a terminal would act on, such as colours,
    line breaks or a change of the writing direction."""
    return ''.join(c if c.isprintable() else c.encode('unicode_escape').decode('ascii')
                   for c in str(text))


def say(text):
    print(printable(text), file=sys.stderr, flush=True)


class _Printable(logging.Formatter):
    def format(self, record):
        return printable(record.getMessage())


# --------------------------------------------------------------------------- #
#  Options
# --------------------------------------------------------------------------- #
def _number(kind, limits):
    low, high = limits

    def parse(text):
        try:
            value = kind(text)
        except ValueError:
            value = None
        if value is None or not low <= value <= high:       # NaN is refused too
            raise argparse.ArgumentTypeError(
                f'{printable(text)} is not a {"whole " if kind is int else ""}number '
                f'from {low} to {high}')
        return value
    return parse


def _file_type(text):
    formats = {e.lstrip('.') for e in images.RAW_EXTS | images.HEIF_EXTS} | {
        'jpg', 'png', 'tif', 'tiff', 'bmp', 'webp'}
    value = text.lower()
    if value in ('all', 'raw', 'jpg', 'heic') or (
            value.startswith('ext:') and value[4:] in formats):
        return value
    raise argparse.ArgumentTypeError(
        f'{printable(text)} is not all, raw, jpg, heic or a format such as ext:nef')


def _weight(text):
    name, _, value = text.partition('=')
    if name not in DEFAULT_WEIGHTS:
        raise argparse.ArgumentTypeError(
            f'{printable(text)} is not like sharpness=20, with one of: '
            + ', '.join(DEFAULT_WEIGHTS))
    return name, _number(int, WEIGHT)(value)


def _parser():
    default = Settings()
    parser = argparse.ArgumentParser(
        prog='python -m curator', description='Select the best photos of a folder.')
    commands = parser.add_subparsers(dest='command', metavar='COMMAND')
    commands.required = True

    p = commands.add_parser(
        'run', help='cull, dedup and rank a photo folder, and export the best',
        description='Cull, dedup and rank a photo folder and select the best photos, like God '
                    'Mode on the page. The photo folder is only read.')
    p.add_argument('photos', metavar='PHOTOS', help='the photo folder')
    p.add_argument('--output', metavar='FOLDER',
                   help='export the selected photos to a new folder in here; without it, '
                        'they are only listed')
    p.add_argument('--profile', choices=list(PROFILES), default=default.profile,
                   help='what to export (default: %(default)s)')
    p.add_argument('--top', type=_number(int, TOP), default=default.top, metavar='N',
                   help='how many photos to select (default: %(default)s)')
    p.add_argument('--strictness', type=_number(float, STRICTNESS), default=default.strictness,
                   metavar='X', help='of the sharpness check, from {} to {} '
                                     '(default: %(default)s)'.format(*STRICTNESS))
    p.add_argument('--no-adaptive', dest='adaptive', action='store_false',
                   help="don't adapt the sharpness limits to the folder")
    p.add_argument('--no-rescue', dest='rescue', action='store_false',
                   help="don't keep soft photos that are good otherwise")
    p.add_argument('--similarity', type=_number(float, SIMILARITY), default=default.similarity,
                   metavar='X', help='from which photos count as duplicates, from {} to {} '
                                     '(default: %(default)s)'.format(*SIMILARITY))
    p.add_argument('--type', type=_file_type, default=default.type, metavar='TYPE',
                   help='all, raw, jpg, heic or a format such as ext:nef (default: %(default)s)')
    p.add_argument('--pairs', choices=['both', 'raw', 'jpg'], default=default.pairs,
                   help='what to keep of a RAW+JPG pair (default: %(default)s)')
    p.add_argument('--weight', type=_weight, action='append', default=[], metavar='NAME=N',
                   help='how much a score counts, from {} to {}; repeat it for more than one '
                        '(default: {})'.format(*WEIGHT, ' '.join(
                            f'{k}={v}' for k, v in DEFAULT_WEIGHTS.items())))
    p.add_argument('--people-coverage', action='store_true',
                   help='select photos so that everyone who is recognised appears, except the '
                        'people you ignored on the page; needs people recognition (see: models)')
    p.add_argument('--alike', type=_number(float, faces.CURRENT.alike_range), metavar='X',
                   help='with --people-coverage: how alike two faces must be to be the same '
                        'person, from {} to {} (default: {})'.format(
                            *faces.CURRENT.alike_range, faces.CURRENT.alike))
    p.add_argument('--suggest-crops', action='store_true',
                   help='say which of the selected photos could get a closer crop, to review '
                        'them on the page; needs people recognition and the model for crop '
                        'suggestions (see: models)')
    p.add_argument('--json', action='store_true', help='write the complete result as JSON')
    p.set_defaults(function=_run)

    p = commands.add_parser('doctor', help='check whether everything works on this computer',
                            description='Check whether everything works on this computer.')
    p.add_argument('--json', action='store_true', help='write the result as JSON')
    p.set_defaults(function=_doctor)

    p = commands.add_parser(
        'models', help='install or remove what optional features need',
        description='Install or remove people recognition, and the model for crop suggestions. '
                    'Both are optional.')
    actions = p.add_subparsers(dest='action', metavar='ACTION')
    actions.required = True
    p = actions.add_parser(
        'install', help='download and check the model files',
        description='Download the model files of people recognition or for crop suggestions, and '
                    'check them. This is the only command that needs a network connection.')
    p.add_argument('models', choices=['people', 'crops'], help='what to install')
    p.add_argument('--from', dest='source', metavar='FOLDER',
                   help='use the files in this folder instead of downloading them')
    p.set_defaults(function=_install)
    p = actions.add_parser(
        'remove', help='delete the model files and what was measured with them',
        description='people: delete the model files of people recognition, all saved face data '
                    'and the face thumbnails. crops: delete the model for crop suggestions and '
                    'where it found bodies. Everything else is kept, also the crops you accepted.')
    p.add_argument('models', choices=['people', 'crops'], help='what to remove')
    p.set_defaults(function=_remove)
    return parser


def _write_json(document):
    print(json.dumps(document, indent=2))        # ASCII only, so any terminal can take it


# --------------------------------------------------------------------------- #
#  run
# --------------------------------------------------------------------------- #
class _Interrupt:
    """The first Ctrl-C asks to stop, the second ends the program at once."""
    asked = False

    def __init__(self):
        names = ('SIGINT', 'SIGBREAK')           # SIGBREAK: Ctrl-Break on Windows
        self._before = {s: signal.signal(s, self._ask)
                        for s in (getattr(signal, n, None) for n in names) if s}

    def _ask(self, *_):
        self.asked = True
        for s in self._before:
            signal.signal(s, signal.SIG_DFL)

    def restore(self):
        for s, handler in self._before.items():
            signal.signal(s, handler)


class _Progress:
    """One line that changes in a terminal; elsewhere a line per step, and one
    every ten seconds."""

    def __init__(self):
        self._live = sys.stderr.isatty()
        self._step, self._next, self._width = None, 0, 0

    def show(self, step, done, total, name):
        now = time.monotonic()
        if step == self._step and now < self._next:
            return
        text = f'{STEPS[step]} {done + 1}/{total}'
        if self._live:
            text = f'{text} · {printable(name)}'[:78]
            print('\r' + text.ljust(self._width), end='', file=sys.stderr, flush=True)
            self._width = len(text)
        else:
            say(text)
        self._step, self._next = step, now + (0.1 if self._live else 10)

    def clear(self):
        if self._width:
            print('\r' + ' ' * self._width + '\r', end='', file=sys.stderr, flush=True)
            self._width = 0


def _missing_support(folder):
    """Warnings about photos in the folder that this computer can't read."""
    found = {os.path.splitext(name)[1].lower() for name in os.listdir(folder)
             if not name.startswith('.')}
    for kind, available, extensions, library in (
            ('RAW', images.HAS_RAWPY, images.RAW_EXTS, 'rawpy'),
            ('HEIC', images.HAS_HEIF, images.HEIF_EXTS, 'pillow-heif')):
        if not available and found & extensions:
            yield (f'The {kind} photos in this folder are skipped, because the library '
                   f'{library} is missing. Install it with: pip install {library}')


def _refusal(args):
    if args.alike is not None and not args.people_coverage:
        return '--alike has no effect alone. Add --people-coverage, or leave it out.'
    if not os.path.isdir(args.photos):
        return f'The photo folder does not exist: {args.photos}'
    try:
        os.listdir(args.photos)
    except OSError as error:
        return f"The photo folder {args.photos} can't be read: {error.strerror}"
    return (folder_problem(args.photos)
            or (output_problem(args.output, args.photos) if args.output is not None else None))


def _run(args):
    problem = _refusal(args)
    if problem:
        say(problem)
        return MISUSED
    settings = Settings(
        strictness=args.strictness, adaptive=args.adaptive, rescue=args.rescue,
        similarity=args.similarity, type=args.type, pairs=args.pairs,
        weights={**DEFAULT_WEIGHTS, **dict(args.weight)}, top=args.top, profile=args.profile,
        people_coverage=args.people_coverage, suggest_crops=args.suggest_crops,
        alike=faces.CURRENT.alike if args.alike is None else args.alike)
    folder = os.path.abspath(args.photos)
    output = os.path.abspath(args.output) if args.output is not None else None
    document = {'version': __version__, 'folder': folder, 'output': output,
                'settings': asdict(settings), 'outcome': None, 'message': '', 'warnings': [],
                'counts': {}, 'people': None, 'photos': [], 'export': None}

    def warn(text):
        document['warnings'].append(text)
        say(text)

    loaded, missing = [], {}
    for entry, needed in ((faces.CURRENT, settings.people_coverage or settings.suggest_crops),
                          (bodies.CURRENT, settings.suggest_crops)):
        try:
            loaded.append(models.load(entry) if needed else None)
        except ModelError as error:
            missing[entry] = f'{error}. Install it with: {entry.install}'
    if missing:
        needed = [what for what, on in (
            ('People Coverage', settings.people_coverage and faces.CURRENT in missing),
            ('Crop suggestions', settings.suggest_crops)) if on]
        return _finish(args, document, FAILED, 'failed', (
            f"{' and '.join(needed)} can't be used: {'. And '.join(missing.values())}"))

    interrupt, progress = _Interrupt(), _Progress()
    try:
        for text in _missing_support(folder):
            warn(text)
        with open_store() as store:
            if notice():
                warn(notice())
            record = store.start_run({'folder': folder, 'output': output, **asdict(settings)})
            code, outcome, message = FAILED, 'failed', 'Photo Curator stopped unexpectedly.'
            try:
                code, outcome, message = _process(store, settings, document, interrupt, progress,
                                                  loaded, warn)
            except (StoreError, OSError) as error:
                message = _text_of(error)
            finally:
                progress.clear()
                try:
                    store.end_run(record, outcome, message, document['photos'])
                except StoreError as error:
                    if outcome != 'failed':
                        code, outcome, message = FAILED, 'failed', _text_of(error)
    except StoreError as error:
        code, outcome, message = FAILED, 'failed', _text_of(error)
    finally:
        interrupt.restore()
    return _finish(args, document, code, outcome, message)


def _finish(args, document, code, outcome, message):
    document.update(outcome=outcome, message=message)
    if args.json:
        _write_json(document)
    elif outcome == 'finished':
        _list_photos(document)
    sys.stdout.flush()                           # the list comes before the message
    say(message)
    return code


def _text_of(error):
    if isinstance(error, OSError) and error.strerror:
        return f'{error.strerror}: {error.filename}' if error.filename else error.strerror
    return str(error)


def _process(store, settings, document, interrupt, progress, loaded, warn):
    """Fill in the document. Returns the exit code, the outcome and a message."""
    def watch(step, done, total, photo):
        if interrupt.asked:
            raise Stopped
        progress.show(step, done, total, photo.name)

    try:
        result = run(store, document['folder'], settings, watch, *loaded)
        if interrupt.asked:
            raise Stopped
    except Stopped:
        return INTERRUPTED, 'interrupted', f'Stopped. {CONTINUES}' + (
            ' Nothing was exported.' if document['output'] else '')

    paths, crops = {}, Counter()
    for d in result.decisions:
        score = result.scores.get(d.name)
        if d.rank:
            paths[d.rank] = score.path
        # Only whether there is one: where it is would say where people are.
        accepted = d.rank and result.crops.get(score.path)
        crop = (None if not d.rank else 'accepted' if accepted and accepted.now()
                else 'suggested' if d.name in result.suggested else None)
        crops[crop] += 1
        document['photos'].append({
            **asdict(d), 'tier': result.tiers.get(d.name), 'marked': d.name in result.marked,
            'score': round(weighted_overall(score, settings.weights), 1) if score else None,
            'crop': crop})
    counts = Counter(d.reason for d in result.decisions)
    document['counts'] = {'photos': len(result.decisions), **counts}
    for kind in ('accepted', 'suggested'):
        if crops[kind] or settings.suggest_crops:
            document['counts'][f'crops {kind}'] = crops[kind]
    if result.no_faces:
        progress.clear()
        warn(f'{_photos(len(result.no_faces))} could not be searched for faces.')
    if result.no_bodies:
        progress.clear()
        warn(f'{_photos(len(result.no_bodies))} could not be searched for whole bodies, so there '
             'is no suggestion for a crop.')
    if not paths:
        return FAILED, 'failed', ('There are no photos in this folder.' if not result.decisions
                                  else 'None of the photos in this folder can be selected.')

    unreadable = counts['unreadable']
    message = f'Selected {len(paths)} of {_photos(len(result.decisions))}.'
    if unreadable:
        message += f' {_photos(unreadable)} could not be read.'
    if result.coverage:
        # Only numbers: neither this nor the saved record says who is in which photo.
        covered, missing = result.coverage.covered, len(result.coverage.missing)
        ignored = result.coverage.ignored
        found = covered + missing + ignored
        document['people'] = {'found': found, 'covered': covered, 'not_covered': missing,
                              'ignored': ignored}
        if not found:
            message += ' No people were found.'
        elif found == ignored:
            message += f' People found: {found}, all of them ignored.'
        else:
            message += (f' People found: {found}, covered: {covered}, not covered: {missing}'
                        + (f', ignored: {ignored}.' if ignored else '.'))
    if crops['accepted']:
        message += f" With a crop that you accepted: {crops['accepted']}."
    if settings.suggest_crops:
        message += f" With a suggestion for a crop: {crops['suggested']}."
        if crops['suggested']:
            message += ' To review them, use the page.'
    if document['output'] is None:
        return INCOMPLETE if unreadable else OK, 'finished', message

    export = export_photos([paths[rank] for rank in sorted(paths)], document['folder'],
                           document['output'], PROFILES[settings.profile],
                           lambda done, total, name: progress.show('export', done, total, name),
                           lambda: interrupt.asked, result.crops)
    document['export'] = asdict(export)
    message += f' Exported {export.exported} of them'
    message += f' to {export.folder}.' if export.folder else '.'
    if export.failed:
        message += f' {_photos(len(export.failed))} could not be exported.'
    if export.stopped:
        return INTERRUPTED, 'interrupted', f'Stopped during the export. {message}'
    if not export.exported:
        return FAILED, 'failed', message
    return INCOMPLETE if unreadable or export.failed else OK, 'finished', message


def _photos(count):
    return f'{count} photo' if count == 1 else f'{count} photos'


def _list_photos(document):
    selected = sorted((p for p in document['photos'] if p['rank']), key=lambda p: p['rank'])
    for p in selected:
        print(f"{p['rank']:>3}  {p['score']:5.1f}  {printable(p['name'])}"
              + (f"  ({p['detail']})" if p['detail'] else '')
              + (f"  (crop {p['crop']})" if p['crop'] else ''))
    export = document['export'] or {'failed': [], 'notes': []}
    for title, lines in (
            ('Could not be read', [(p['name'], p['detail']) for p in document['photos']
                                   if p['reason'] == 'unreadable']),
            ('Not exported', [(p['name'], p['reason']) for p in export['failed']]),
            ('Good to know', [(p['name'], p['note']) for p in export['notes']])):
        if lines:
            print(f'\n{title}:')
            for name, text in lines:
                print(f'  {printable(name)}: {printable(text)}')


# --------------------------------------------------------------------------- #
#  doctor
# --------------------------------------------------------------------------- #
def _checks():
    """(name, `ok`, `warning` or `failed`, explanation) for each check."""
    yield 'Photo Curator', 'ok', __version__
    yield 'Python', 'ok', f'{platform.python_version()} ({sys.executable})'
    for kind, available, library in (('RAW photos', images.HAS_RAWPY, 'rawpy'),
                                     ('HEIC photos', images.HAS_HEIF, 'pillow-heif')):
        if available:
            yield kind, 'ok', 'can be read'
        else:
            yield kind, 'warning', (f"can't be read, because the library {library} is missing. "
                                    f'Install it with: pip install {library}')
    try:
        with open_store() as store:
            store.check_writable()
        if notice():
            yield 'Data folder', 'warning', notice()
        else:
            yield 'Data folder', 'ok', str(data_folder())
    except StoreError as error:
        text = str(error)
        folder = str(data_folder())
        yield 'Data folder', 'failed', text if folder in text else f'{folder}: {text}'
    for name, entry in (('People recognition', faces.CURRENT),
                        ('Crop suggestions', bodies.CURRENT)):
        try:
            if not models.is_installed(entry):
                yield name, 'ok', f'not installed. It is optional. Install it with: {entry.install}'
            elif entry is bodies.CURRENT and not _has_people_recognition():
                yield name, 'ok', f'installed, but not usable yet. {_needs_people()}'
            else:
                yield name, 'ok', 'installed'
        except ModelError as error:
            yield name, 'warning', f"can't be used: {error}. Install it again with: {entry.install}"


def _doctor(args):
    checks = [dict(zip(('name', 'result', 'detail'), check)) for check in _checks()]
    failed = any(c['result'] == 'failed' for c in checks)
    if args.json:
        _write_json({'version': __version__, 'ok': not failed, 'checks': checks})
    else:
        for c in checks:
            print(f"{c['result']:<8} {c['name']}: {printable(c['detail'])}")
    return FAILED if failed else OK


# --------------------------------------------------------------------------- #
#  models
# --------------------------------------------------------------------------- #
def _has_people_recognition():
    try:
        return models.is_installed(faces.CURRENT)
    except ModelError:
        return False


def _needs_people():
    return ('Crop suggestions also need people recognition. Install it with: '
            + faces.CURRENT.install)


def _install(args):
    crops, source = args.models == 'crops', args.source
    entry = bodies.CURRENT if crops else faces.CURRENT

    def say_what_is_missing():
        if crops and not _has_people_recognition():
            say(_needs_people())
    if source is not None and not os.path.isdir(source):
        say(f'The folder does not exist: {source}')
        return MISUSED
    needed = models.missing(entry)
    if not needed:
        say(f'Already installed in {models.models_folder()}. Nothing was downloaded.')
        say_what_is_missing()
        return OK
    say(('Crop suggestions need this file, ' if crops else 'People recognition needs these files, ')
        + f'{models.megabytes(sum(file.size for file in needed))} in total:')
    for file in needed:
        say(f'  {file.title}. Licence: {file.licence}. '
            f'{file.name} ({models.megabytes(file.size)}), from {source or file.url}')
    again = 'To try again, run the same command' + (
        '.' if source else ', or download the files yourself and add: --from FOLDER')
    try:
        models.install(entry, source, say)
        say(f'Installed in {models.models_folder()}.'
            + ('' if crops else ' The People view on the page can use it now.'))
        say_what_is_missing()
        return OK
    except ModelError as error:
        say(f'{error}.')
        say(again)
        return FAILED
    except KeyboardInterrupt:
        say('Stopped. Nothing incomplete was installed.')
        say(again)
        return INTERRUPTED


def _remove(args):
    deleted, problems = [], []

    def attempt(what, function):
        try:
            if function():
                deleted.append(what)
        except (ModelError, StoreError) as error:
            problems.append(str(error))
        except OSError as error:
            problems.append(_text_of(error))

    if args.models == 'crops':
        entry, data, memory, others = (bodies.CURRENT, 'body data', 'bodies',
                                       'the crops you accepted')
        attempt('the model file', lambda: models.remove(entry))
        attempt('the body data', lambda: _delete_measurements(bodies.STEP_PREFIX))
    else:
        entry, data, memory, others = (faces.CURRENT, 'face data', 'faces',
                                       'the tiers you set by hand')
        attempt('the model files', lambda: models.remove(entry))
        attempt('the face data', lambda: _delete_measurements(faces.STEP_PREFIX))
        attempt('the face thumbnails', _delete_face_thumbnails)
    if deleted:
        say(f'Deleted: {", ".join(deleted)}. Everything else was kept, such as {others}.')
        say(f'If Photo Curator is running, quit it: it can still have {memory} in memory.')
    elif not problems:
        say(f'There was nothing to delete: {entry.name} is not installed, and there is no {data}.')
    for kept in sorted(data_folder().glob('*-damaged-*.db')):
        say(f'This damaged file was kept and can contain {data}. Delete it if you do not need '
            f'it: {kept}')
    for problem in problems:
        say(f'Not everything could be deleted: {problem}')
    return FAILED if problems else OK


def _delete_measurements(prefix):
    if not (data_folder() / FILE_NAME).exists():       # opening it would create it
        return False
    with open_store() as store:
        return store.delete_measurements(prefix)


def _delete_face_thumbnails():
    if not folders.FACE_DIR.exists():
        return False
    shutil.rmtree(folders.FACE_DIR)
    return True


# --------------------------------------------------------------------------- #
def main(argv=None):
    for stream in (sys.stdout, sys.stderr):      # a name that the terminal can't show
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(errors='backslashreplace')
    handler = logging.StreamHandler()
    handler.setFormatter(_Printable())
    logging.basicConfig(level=logging.WARNING, handlers=[handler])
    args = _parser().parse_args(argv)
    try:
        code = args.function(args)
        sys.stdout.flush()
        return code
    except BrokenPipeError:                      # such as `… | head`
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return FAILED
