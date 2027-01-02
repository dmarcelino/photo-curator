"""The command line: `python -m curator run PHOTOS`, `doctor` and `models`.

The result goes to the standard output, everything else to the standard error
output, so scripts can read the one without the other.
"""

import argparse
import json
import logging
import os
import platform
import signal
import sys
import time
from collections import Counter
from dataclasses import asdict

from . import (__version__, bodies, dates, faces, folders, images, improvements, models,
               paths)
from .decide import WITHOUT_DATE, weighted_overall
from .export import PROFILES, export_photos, output_problem
from .folders import folder_problem
from .models import IncludedError, ModelError
from .pipeline import (DEFAULT_WEIGHTS, FILE_TYPES, SETTINGS, Settings, defaults, file_type,
                       limits_of, run)
from .store import INCLUDED, StoreError, damaged_files, delete_measured, notice, open_store
from .workers import Stopped

OK, FAILED, MISUSED, INCOMPLETE, INTERRUPTED = 0, 1, 2, 3, 130

STEPS = {'dates': 'Reading when the photos were taken', 'cull': 'Culling',
         'dedup': 'Finding duplicates', 'rank': 'Ranking',
         'others': 'Scoring the photos that are left out', 'faces': 'Looking for faces',
         'sharpness': 'Checking how sharp the faces are',
         'lightness': 'Checking how light the faces are', 'bodies': 'Looking for whole bodies',
         'export': 'Exporting'}

# What --people-coverage means without a number: what it did when it took none.
EACH_WITHOUT_NUMBER = 2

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
    value = file_type(text)
    if value:
        return value
    raise argparse.ArgumentTypeError(f'{printable(text)} is not {FILE_TYPES}')


def _weight(text):
    name, _, value = text.partition('=')
    if name not in DEFAULT_WEIGHTS:
        raise argparse.ArgumentTypeError(
            f'{printable(text)} is not like sharpness=20, with one of: '
            + ', '.join(DEFAULT_WEIGHTS))
    return name, _number(int, limits_of('weights'))(value)


def _limit(end):
    def parse(text):
        try:
            return dates.limit(text, end)
        except ValueError:
            raise argparse.ArgumentTypeError(
                f'{printable(text)} is not a date such as 2026-06-01, or a date with a time '
                'such as "2026-06-01 18:30"') from None
    return parse


def _parser():
    default = defaults()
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
    p.add_argument('--original-names', action='store_true',
                   help="with --output: keep the photos' file names, without the rank in front "
                        'of them; of two photos with the same name, the second one gets a number')
    p.add_argument('--top', type=_number(int, limits_of('top')), default=default.top,
                   metavar='N',
                   help='how many photos to select (default: %(default)s)')
    p.add_argument('--from', dest='start', type=_limit(end=False), metavar='DATE',
                   help='only photos that were taken from this day on, such as 2026-06-01, or '
                        'from this minute on, such as "2026-06-01 18:30"; leaves out photos '
                        'without a date')
    p.add_argument('--to', dest='end', type=_limit(end=True), metavar='DATE',
                   help='only photos that were taken until the end of this day or minute')
    p.add_argument('--strictness', type=_number(float, limits_of('strictness')),
                   default=default.strictness, metavar='X',
                   help='of the sharpness check, from {} to {} '
                        '(default: %(default)s)'.format(*limits_of('strictness')))
    p.add_argument('--no-adaptive', dest='adaptive', action='store_false',
                   help="don't adapt the sharpness limits to the folder")
    p.add_argument('--no-rescue', dest='rescue', action='store_false',
                   help="don't keep soft photos that are good otherwise")
    p.add_argument('--similarity', type=_number(float, limits_of('similarity')),
                   default=default.similarity, metavar='X',
                   help='from which photos count as duplicates, from {} to {} '
                        '(default: %(default)s)'.format(*limits_of('similarity')))
    p.add_argument('--type', type=_file_type, default=default.type, metavar='TYPE',
                   help=f'{FILE_TYPES} (default: %(default)s)')
    p.add_argument('--pairs', choices=list(SETTINGS['pairs'].choices), default=default.pairs,
                   help='what to keep of a RAW+JPG pair (default: %(default)s)')
    p.add_argument('--weight', type=_weight, action='append', default=[], metavar='NAME=N',
                   help='how much a score counts, from {} to {}; repeat it for more than one '
                        '(default: {})'.format(*limits_of('weights'), ' '.join(
                            f'{k}={v}' for k, v in default.weights.items())))
    p.add_argument('--people-coverage', type=_number(int, limits_of('people_coverage')),
                   nargs='?', const=EACH_WITHOUT_NUMBER, default=default.people_coverage,
                   metavar='N',
                   help='select photos so that everyone who is recognised appears, in N photos '
                        'if possible, except the people you ignored on the page; N is from {} to '
                        '{}, 0 is off, and without N it is {} (default: %(default)s); put PHOTOS '
                        'before this option, or it is read as N; needs people recognition '
                        '(see: models)'.format(*limits_of('people_coverage'),
                                               EACH_WITHOUT_NUMBER))
    p.add_argument('--alike', type=_number(float, limits_of('alike')), metavar='X',
                   help='with --people-coverage: how alike two faces must be to be the same '
                        'person, from {} to {} (default: {})'.format(
                            *limits_of('alike'), default.alike))
    p.add_argument('--suggest-crops', action='store_true',
                   help='say which of the selected photos could get a closer crop, to review '
                        'them on the page')
    p.add_argument('--suggest-brighter', action='store_true',
                   help='say for which of the selected photos there is a brighter version, '
                        'because the faces are dark, to review them on the page')
    p.add_argument('--json', action='store_true', help='write the complete result as JSON')
    p.set_defaults(function=_run)

    p = commands.add_parser('doctor', help='check whether everything works on this computer',
                            description='Check whether everything works on this computer.')
    p.add_argument('--json', action='store_true', help='write the result as JSON')
    p.set_defaults(function=_doctor)

    p = commands.add_parser(
        'models', help='install or remove what optional features need',
        description='Install people recognition, which is optional, or remove it. What the '
                    'suggestions in Finish need is part of Photo Curator, so only their data can '
                    'be removed.')
    actions = p.add_subparsers(dest='action', metavar='ACTION')
    actions.required = True
    p = actions.add_parser(
        'install', help='download and check the model file',
        description='Download the model file of people recognition, and check it. This is the '
                    'only command that needs a network connection.')
    p.add_argument('models', choices=['people'], help='what to install')
    p.add_argument('--from', dest='source', metavar='FOLDER',
                   help='use the file in this folder instead of downloading it')
    p.set_defaults(function=_install)
    p = actions.add_parser(
        'remove', help='delete installed model files and what was measured with them',
        description='people: delete the model file of people recognition, all saved face data '
                    'and the face thumbnails. crops: delete what was measured for suggestions in '
                    'Finish: where faces and bodies are, and how light the faces are. Everything '
                    'else is kept, also the crops and brighter versions you accepted and the '
                    'models that are part of Photo Curator.')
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
    DOWNLOAD = 'download'

    def __init__(self):
        self._live = sys.stderr.isatty()
        self._step, self._next, self._width = None, 0, 0

    def show(self, step, done, total, name):
        self._show(step, f'{STEPS[step]} {done + 1}/{total}', f' · {printable(name)}')

    def show_download(self, done, total):
        self._show(self.DOWNLOAD, f'{done * 100 // total}% of {models.megabytes(total)}')

    def _show(self, step, text, more=''):
        now = time.monotonic()
        if step == self._step and now < self._next:
            return
        if self._live:
            text = (text + more)[:78]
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
        return ('--alike has no effect alone. Add --people-coverage, with 1 or more if you give a '
                'number, or leave --alike out.')
    if args.start and args.end and args.start > args.end:
        return (f'The start, {args.start.replace("T", " ")}, is after the end, '
                f'{args.end.replace("T", " ")}.')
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
        original_names=args.original_names,
        people_coverage=args.people_coverage, suggest_crops=args.suggest_crops,
        suggest_brighter=args.suggest_brighter,
        alike=defaults().alike if args.alike is None else args.alike,
        start=args.start, end=args.end)
    folder = os.path.abspath(args.photos)
    output = os.path.abspath(args.output) if args.output is not None else None
    document = {'version': __version__, 'folder': folder, 'output': output,
                'settings': asdict(settings), 'outcome': None, 'message': '', 'warnings': [],
                'counts': {}, 'people': None, 'photos': [], 'export': None}

    def warn(text):
        document['warnings'].append(text)
        say(text)

    loaded, problems, kinds = [], [], improvements.asked_for(settings)
    needed = [(faces.CURRENT, ['People Coverage'] if settings.people_coverage else [])]
    # Crops come first in all messages, although they are looked for last.
    needed += [(entry, [kind.feature for kind in reversed(kinds) if entry in kind.entries()])
               for entry in improvements.entries_of(kinds)]
    for entry, those in needed:
        try:
            loaded.append(models.load(entry) if those else None)
        except ModelError as error:
            problems += [f"{what} can't be used: {_with_advice(error)}" for what in those]
    if problems:
        return _finish(args, document, FAILED, 'failed', ' '.join(problems))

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


def _with_advice(error):
    """Why People Coverage or suggestions can't be used, and what to do about it."""
    return (f'{error}.' if isinstance(error, IncludedError)
            else f'{error}. Install it with: {faces.CURRENT.install}')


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
        model, *for_improvements = loaded
        result = run(store, document['folder'], settings, watch, model, for_improvements)
        if interrupt.asked:
            raise Stopped
    except Stopped:
        return INTERRUPTED, 'interrupted', f'Stopped. {CONTINUES}' + (
            ' Nothing was exported.' if document['output'] else '')

    paths, crops, brighter = {}, Counter(), Counter()
    for d in result.decisions:
        score = result.scores.get(d.name)
        if d.rank:
            paths[d.rank] = score.path
        # Only whether there is one: more would say where people are, or how light they are.
        crop = d.rank and _state(result.crops.get(score.path), d.name in result.suggested('crops'))
        light = d.rank and _state(result.brighter.get(score.path),
                                  d.name in result.suggested('brighter'))
        crops[crop] += 1
        brighter[light] += 1
        document['photos'].append({
            **asdict(d), 'tier': result.tiers.get(d.name), 'marked': d.name in result.marked,
            'decided': result.decided.get(d.name),
            'score': round(weighted_overall(score, settings.weights), 1) if score else None,
            'crop': crop, 'brighter': light})
    counts = Counter(d.reason for d in result.decisions)
    document['counts'] = {'photos': len(result.decisions), **counts}
    for what, those, on in (('crops', crops, settings.suggest_crops),
                            ('brighter', brighter, settings.suggest_brighter)):
        for kind in ('accepted', 'suggested'):
            if those[kind] or on:
                document['counts'][f'{what} {kind}'] = those[kind]
    for names, what in (
            (result.no_faces, 'searched for faces.'),
            (result.not_searched('brighter'), 'checked for dark faces, so there is no suggestion '
                                              'for a brighter version.'),
            (result.not_searched('crops'), 'searched for whole bodies, so there is no suggestion '
                                           'for a crop.')):
        if names:
            progress.clear()
            warn(f'{_photos(len(names))} could not be {what}')
    outside = counts['other date']
    if not paths:
        return FAILED, 'failed', (
            'There are no photos in this folder.' if not result.decisions
            else 'No photo in this folder was taken in these dates, so nothing was measured.'
            if outside == len(result.decisions)
            else 'None of the photos in this folder can be selected.')

    unreadable = counts['unreadable']
    message = f'Selected {len(paths)} of {_photos(len(result.decisions))}.'
    if settings.start or settings.end:
        without = sum(d.detail == WITHOUT_DATE for d in result.decisions)
        message += (f' {_photos(outside)} {"was" if outside == 1 else "were"} outside the dates'
                    + (f', {without} of them without a date.' if without else '.'))
    if unreadable:
        message += f' {_photos(unreadable)} could not be read.'
    if result.coverage:
        # Only numbers: neither this nor the saved record says who is in which photo.
        covered, missing = result.coverage.covered, len(result.coverage.missing)
        ignored = result.coverage.ignored
        found = covered + missing + ignored
        document['people'] = {'found': found, 'covered': covered, 'not_covered': missing,
                              'ignored': ignored, 'reached': result.coverage.reached}
        if not found:
            message += ' No people were found.'
        elif found == ignored:
            message += f' People found: {found}, all of them ignored.'
        else:
            message += (f' People found: {found}, covered: {covered}, not covered: {missing}'
                        + (f', ignored: {ignored}.' if ignored else '.'))
            each = settings.people_coverage
            if each > 1:
                message += (f' People who appear at least {"twice" if each == 2 else f"{each} times"}'
                            f': {result.coverage.reached}.')
    # What the user decided on the page, so that nobody wonders about the selection.
    chosen = {d.name for d in result.decisions if d.rank}
    included = [name for name, choice in result.decided.items() if choice == INCLUDED]
    removed = len(result.decided) - len(included)
    if chosen.intersection(included):
        message += f' Included by you: {len(chosen.intersection(included))}.'
    if len(included) > len(chosen.intersection(included)):
        count = len(included) - len(chosen.intersection(included))
        message += f' {_photos(count)} that you included could not be selected.'
    if removed:
        message += f' Removed by you: {removed}.'
    if crops['accepted']:
        message += f" With a crop that you accepted: {crops['accepted']}."
    if brighter['accepted']:
        message += f" With a brighter version that you accepted: {brighter['accepted']}."
    if settings.suggest_crops:
        message += f" With a suggestion for a crop: {crops['suggested']}."
    if settings.suggest_brighter:
        message += f" With a suggestion for a brighter version: {brighter['suggested']}."
    if (settings.suggest_crops and crops['suggested']
            or settings.suggest_brighter and brighter['suggested']):
        message += ' To review them, use the page.'
    if document['output'] is None:
        return INCOMPLETE if unreadable else OK, 'finished', message

    export = export_photos([paths[rank] for rank in sorted(paths)], document['folder'],
                           document['output'], PROFILES[settings.profile],
                           lambda done, total, name: progress.show('export', done, total, name),
                           lambda: interrupt.asked, result.crops, brighter=result.brighter,
                           original_names=settings.original_names)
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


def _state(accepted, suggested):
    """What a result says about the crop or the brighter version of a selected photo."""
    return 'accepted' if accepted and accepted.now() else 'suggested' if suggested else None


def _photos(count):
    return f'{count} photo' if count == 1 else f'{count} photos'


def _list_photos(document):
    selected = sorted((p for p in document['photos'] if p['rank']), key=lambda p: p['rank'])
    for p in selected:
        print(f"{p['rank']:>3}  {p['score']:5.1f}  {printable(p['name'])}"
              + (f"  ({p['detail']})" if p['detail'] else '')
              + (f"  (crop {p['crop']})" if p['crop'] else '')
              + (f"  (brighter version {p['brighter']})" if p['brighter'] else ''))
    export = document['export'] or {'failed': [], 'notes': []}
    for title, lines in (
            ('Could not be read', [(p['name'], p['detail']) for p in document['photos']
                                   if p['reason'] == 'unreadable']),
            ('Included by you, but not selected', [
                (p['name'], p['reason']) for p in document['photos']
                if p['decided'] == INCLUDED and not p['rank'] and p['reason'] != 'unreadable']),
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
            yield 'Data folder', 'ok', str(paths.data_folder())
    except StoreError as error:
        text = str(error)
        folder = str(paths.data_folder())
        yield 'Data folder', 'failed', text if folder in text else f'{folder}: {text}'
    try:
        yield 'People recognition', 'ok', 'installed' if models.is_installed(faces.CURRENT) else (
            f'not installed. It is optional. Install it with: {faces.CURRENT.install}')
    except ModelError as error:
        yield 'People recognition', 'warning', f"can't be used: {_with_advice(error)}"
    for kind in reversed(improvements.KINDS):        # crops first, as in all messages
        try:
            for entry in kind.entries():
                models.is_installed(entry)
            yield kind.feature, 'ok', 'can be used'
        except ModelError as error:
            yield kind.feature, 'warning', f"can't be used: {_with_advice(error)}"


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
def _install(args):
    entry, source = faces.CURRENT, args.source
    if source is not None and not os.path.isdir(source):
        say(f'The folder does not exist: {source}')
        return MISUSED
    try:
        models.is_installed(entry)
    except IncludedError as error:
        say(f'{error}. Nothing was downloaded.')
        return FAILED
    except ModelError:
        pass                                     # this is what installing repairs
    needed = models.missing(entry)
    if not needed:
        say(f'Already installed in {models.models_folder()}. Nothing was downloaded.')
        return OK
    say(f'People recognition needs {"this file" if len(needed) == 1 else "these files"}, '
        f'{models.megabytes(sum(file.size for file in needed))} in total:')
    for file in needed:
        say(f'  {file.title}. Licence: {file.licence}. '
            f'{file.name} ({models.megabytes(file.size)}), from {source or file.url}')
    again = 'To try again, run the same command' + (
        '.' if source else ', or download what is missing yourself and add: --from FOLDER')
    progress = _Progress()
    try:
        models.install(entry, source, say, progress.show_download)
        progress.clear()
        say(f'Installed in {models.models_folder()}. The People view on the page can use it now.')
        return OK
    except ModelError as error:
        progress.clear()
        say(f'{error}.')
        say(again)
        return FAILED
    except KeyboardInterrupt:
        progress.clear()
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
        nothing, data, memory, others = (
            'no suggestions were looked for', 'data about where people are', 'where people are',
            'the crops and brighter versions you accepted')
        attempt('the model file of an earlier version', lambda: models.remove(bodies.CURRENT))
        attempt('what was measured about faces for suggestions',
                lambda: delete_measured(faces.FOUND_PREFIX))
        attempt('where bodies were found', lambda: delete_measured(bodies.STEP_PREFIX))
    else:
        nothing, data, memory, others = (
            f'{faces.CURRENT.name} is not installed, and there is no face data', 'face data',
            'faces', 'the tiers you set by hand')
        attempt('the model files', lambda: models.remove(faces.CURRENT))
        attempt('the face data', lambda: delete_measured(faces.STEP_PREFIX))
        attempt('the face thumbnails', folders.delete_face_thumbnails)
    if deleted:
        say(f'Deleted: {", ".join(deleted)}. Everything else was kept, such as {others}.')
        say(f'If Photo Curator is running, quit it: it can still have {memory} in memory.')
    elif not problems:
        say(f'There was nothing to delete: {nothing}.')
    for kept in damaged_files():
        say(f'This damaged file was kept and can contain {data}. Delete it if you do not need '
            f'it: {kept}')
    for problem in problems:
        say(f'Not everything could be deleted: {problem}')
    return FAILED if problems else OK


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
