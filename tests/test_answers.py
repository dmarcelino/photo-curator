"""The fields of the server's answers, which the page relies on.

RECORDED has every field with its kind, but no values. If an answer loses a field, gets a new
one or changes the kind of one, the test fails and names the field. If that is on purpose, change
the line of the field below, or add one. `not always` means that some objects don't have it."""

from collections import Counter, defaultdict

import pytest
from fake_faces import PEOPLE, dark_photo, face_photo
from helpers import blurred, save, scene
from page_helpers import accept_crop, choose, start, wait_until_done
from PIL import Image, ImageDraw
from PIL.TiffImagePlugin import IFDRational

from curator import dates, images, models
from curator.models import ModelError

# ----------------------------------------------------------------------------- the recording

def under(field, fields):
    """The same fields in an object that is the value of `field`."""
    return ''.join(f'{field}.{line}\n' for line in fields.split('\n') if line)


STEP = """
progress: number
running: bool
status: text
"""

RANGE = """
range: object
range.end: null or text
range.start: null or text
"""

FACE = """
name: text
path: text
thumb: text
"""

# What Rank and Finish show, and what every change of the selection answers.
RANKING = RANGE + """
brighter_suggestions: null or object
brighter_suggestions.complete: bool
crop_suggestions: null or object
crop_suggestions.complete: bool
cull_changed: bool
folder: null or text
not_searched: text
only_scored: null or object
only_scored.scored: number
only_scored.total: number
removed: number
taken_out: number

coverage: null or object
coverage.applied: bool
coverage.covered: number, not always
coverage.ignored: list, not always
coverage.ignored[]: object
coverage.message: text, not always
coverage.missing: list, not always
coverage.missing[]: object
coverage.people: number, not always

photos: list
photos[]: object
photos[].accepted_thumb: text, not always
photos[].blurred_face: bool
photos[].brighter: object, not always
photos[].brighter.accepted: bool
photos[].brighter.before: text
photos[].brighter.kept: bool
photos[].brighter.versions: list
photos[].brighter.versions[]: object
photos[].brighter.versions[].accepted: bool
photos[].brighter.versions[].image: text
photos[].brighter.versions[].kind: text
photos[].cropped: bool, not always
photos[].crops: list, not always
photos[].crops[]: object
photos[].crops[].accepted: bool
photos[].crops[].image: text
photos[].crops[].kind: text
photos[].crops[].zoom: null or number
photos[].detail: object
photos[].detail.Balance: number
photos[].detail.Color harmony: number
photos[].detail.Colorfulness: number
photos[].detail.Dynamic range: number
photos[].detail.Exposure: number
photos[].detail.Horizon level: number
photos[].detail.Noise (clean): number
photos[].detail.Rule of thirds: number
photos[].detail.Tonal range: number
photos[].detail.White balance: number
photos[].for_coverage: bool
photos[].name: text
photos[].path: text
photos[].rank: number
photos[].score: text
photos[].scores: object
photos[].scores.aesthetic: number
photos[].scores.color: number
photos[].scores.composition: number
photos[].scores.sharpness: number
photos[].scores.technical: number
photos[].thumb: text
photos[].whole: text, not always
""" + ''.join(under(f'coverage.{those}[]', FACE + 'reason: text')
              for those in ('missing', 'ignored'))

RECORDED = {
    '/api/progress/dates': """
done: number
error: null or text
folder: null or text
running: bool
sessions: list
sessions[]: object
sessions[].count: number
sessions[].first: text
sessions[].last: text
times: list
times[]: text
total: number
undated: number
""",
    '/api/progress/cull': STEP + RANGE + """
photos: list
photos[]: object
photos[].badge: text
photos[].badgeType: text
photos[].fmt: text
photos[].heic: bool
photos[].kept: bool
photos[].name: text
photos[].path: text
photos[].raw: bool
photos[].rejected: bool
photos[].score: text
photos[].thumb: text
photos[].tier: text
stats: object
stats.blurry: number
stats.images: number
stats.sharp: number
stats.soft: number
""",
    '/api/progress/dedup': STEP + RANGE + """
photos: list
photos[]: object
photos[].badge: text
photos[].badgeType: text
photos[].group: number
photos[].kept: bool
photos[].name: text
photos[].path: text
photos[].score: text
photos[].thumb: text
stats: object
stats.groups: number
""",
    '/api/progress/rank': STEP + RANKING + """
stats: object
stats.images: number
""",
    '/api/progress/finish': STEP + RANKING,
    '/api/progress/people': STEP + RANGE + """
stats: object
stats.faces: number
stats.images: number
""",
    '/api/progress/export': STEP + """
result: null or object
result.exported: number
result.failed: list
result.failed[]: object
result.failed[].name: text
result.failed[].reason: text
result.folder: null or text
result.notes: list
result.notes[]: object
result.notes[].name: text
result.notes[].note: text
result.stopped: bool
result.total: number
""",
    '/api/progress/install': STEP + """
error: null or text
""",
    '/api/weights': RANKING + """
ok: bool
""",
    '/api/people': """
ignored: list
ignored[]: list
ignored[][]: object
partly: list
partly[]: object
people: list
people[]: list
people[][]: object
small: list
small[]: object
""" + ''.join(under(those, FACE + 'ignored: bool\nnumber: number')
              for those in ('ignored[][]', 'partly[]', 'people[][]', 'small[]')),
    '/api/ranges': ''.join(f"""
{step}: object
{step}.from: null or text
{step}.next: null or object
{step}.next.end: text
{step}.next.start: text
{step}.used: null or object
{step}.used.end: {used}
{step}.used.start: {used}
""" for step, used in (('dedup', 'text'), ('rank', 'null or text'), ('people', 'text'))),
    '/api/shortcuts': """
heif: bool
rawpy: bool
recent: list
recent[]: text
sd: list
sd[]: object
sd[].brand: null or text
sd[].path: text
""",
    '/api/exif': """
aperture: text, not always
camera: text, not always
date: text, not always
focal: text, not always
iso: text, not always
lat: number, not always
lens: text, not always
lon: number, not always
shutter: text, not always
time: text, not always
""",
}


# ---------------------------------------------------------------------- comparing it with answers

def kind_of(value):
    """The kind of a value in JSON. It has only one for numbers, as the page's script does."""
    if value is None:
        return 'null'
    return {bool: 'bool', int: 'number', float: 'number', str: 'text', list: 'list',
            dict: 'object'}[type(value)]


def fields_of(answers):
    """{field: its kinds} in these answers of one route, such as {'photos[].name': 'text'}. A
    field that some of the objects don't have is `not always` there."""
    kinds, objects, having = defaultdict(set), Counter(), Counter()

    def look(value, field):
        kinds[field].add(kind_of(value))
        if isinstance(value, dict):
            objects[field] += 1
            for key, part in value.items():
                having[f'{field}.{key}'] += 1
                look(part, f'{field}.{key}')
        elif isinstance(value, list):
            for part in value:
                look(part, f'{field}[]')
    for answer in answers:
        look(answer, '')

    def described(field):
        optional = field in having and having[field] < objects[field.rpartition('.')[0]]
        return ' or '.join(sorted(kinds[field])) + (', not always' if optional else '')
    return {field.lstrip('.'): described(field) for field in kinds if field}


def differences(text, seen):
    recorded = dict(line.split(': ') for line in text.split('\n') if line)
    return ([f'{field} is gone. It was: {kind}' for field, kind in recorded.items()
             if field not in seen]
            + [f'{field} is new. It is: {kind}' for field, kind in seen.items()
               if field not in recorded]
            + [f'{field} is now: {seen[field]}. It was: {kind}'
               for field, kind in recorded.items() if seen.get(field, kind) != kind])


# ------------------------------------------------------------------------------ the photos

def fail_with(error):
    def fail(*args, **options):
        raise error
    return fail


@pytest.fixture
def folder(tmp_path, body_model):
    """Photos for which every field has a value: suggestions of each kind, people whole, at the
    edge and small, a blurry photo, and one without a date."""
    folder = tmp_path / 'photos'

    def taken(hour):
        return f'2024:06:01 {hour}:00:00'
    dark_photo(folder / 'both.png', 'shadow', size=(1200, 900), start=500, taken=taken(10))
    dark_photo(folder / 'dark.png', 'dusk', seed=2, size=(700, 300), start=300, taken=taken(11))
    dark_photo(folder / 'far.png', 'yellow', seed=3, size=(1200, 900), start=500, taken=taken(18))
    face_photo(folder / 'near.png', 'red', 'green', seed=4, taken=taken(19))
    face_photo(folder / 'edge.png', 'pink', seed=5, start=0, taken=taken(20))
    small = scene(6, (400, 300)).convert('L').convert('RGB')
    ImageDraw.Draw(small).rectangle((200, 100, 229, 129), fill=PEOPLE['blue'][::-1])
    save(folder / 'small.png', small, taken=taken(21))
    save(folder / 'blurry.png', blurred(scene(7).convert('L')), taken=taken(21))
    save(folder / 'undated.png', scene(8, (400, 300)).convert('L'))
    return folder


def with_camera(path):
    exif = Image.Exif()
    exif[0x010F], exif[0x0110] = 'Canon', 'Canon EOS R5'
    exif.get_ifd(0x8769).update({
        0x829A: IFDRational(1, 250), 0x829D: IFDRational(28, 10), 0x8827: 400,
        0x920A: IFDRational(50), 0xA434: 'RF50mm F1.8 STM'})
    exif.get_ifd(0x8825).update({1: 'N', 2: (1.0, 0.0, 0.0), 3: 'E', 4: (2.0, 0.0, 0.0)})
    return save(path, scene(1, (200, 150)), taken='2024:06:01 12:30:45', exif=exif)


# ------------------------------------------------------------------------------- the answers

def test_the_fields_of_every_answer(folder, tmp_path, client, app, monkeypatch, one_at_a_time):
    answers = defaultdict(list)

    def ask(route, **query):
        response = client.get(route, query_string=query)
        assert response.status_code == 200
        answers[route].append(response.json)
        return response.json

    def look():
        """Ask for everything that the page shows, as it is now."""
        for step in ('dates', 'cull', 'dedup', 'rank', 'finish', 'people', 'export', 'install'):
            ask(f'/api/progress/{step}')
        ask('/api/people')
        ask('/api/ranges', folder=str(folder))
        answers['/api/weights'].append(choose(client))
    look()                                               # nothing was started yet

    # Camera cards, recent folders and the details of a photo.
    camera = with_camera(tmp_path / 'card' / 'DCIM' / '100CANON' / 'IMG_1.jpg')
    save(tmp_path / 'card' / 'DCIM' / 'other' / 'x.jpg', scene(2, (200, 150)))
    monkeypatch.setattr(app, '_sd_roots', lambda: [tmp_path / 'card'])
    app.save_recent(str(camera.parent))
    ask('/api/shortcuts')
    ask('/api/exif', path=str(camera))
    ask('/api/exif', path=str(save(camera.parent / 'without.jpg', scene(3, (200, 150)))))

    # Dates, once in vain.
    for broken in (True, False):
        with monkeypatch.context() as patch:
            if broken:
                patch.setattr(dates, 'read', fail_with(OSError(5, 'broken card')))
            assert client.post('/api/dates', json={'folder': str(folder)}).json == {'ok': True}
            wait_until_done(client, 'dates')
        ask('/api/progress/dates')

    # A Rank that is stopped, without People Coverage, which is then switched on.
    with monkeypatch.context() as patch:
        read, seen = images.imread_bgr, []

        def then_stop(path, *options):
            seen.append(path)
            if len(seen) == 2:
                client.post('/api/stop/rank')
            return read(path, *options)
        patch.setattr(images, 'imread_bgr', then_stop)
        assert start(client, 'rank', folder)['status'].startswith('Stopped')
    choose(client, people_coverage=True)
    look()

    # God Mode, with a range of dates.
    options = {'people_coverage': True, 'suggest_crops': True, 'suggest_brighter': True,
               'topn': 5}
    start(client, 'cull', folder, start='2024-06-01', end='2024-06-01')
    for step in ('dedup', 'rank', 'finish'):
        assert start(client, step, folder, **options)['status'].startswith('Done')
    look()

    # What the user decides then.
    ask('/api/people')
    ignored = answers['/api/people'][-1]['people'][0]
    assert client.post('/api/people/ignore', json={
        'faces': [{k: face[k] for k in ('path', 'number')} for face in ignored],
        'ignored': True}).json == {'ok': True}
    accept_crop(client, folder, 'far.png')
    assert client.post('/api/brighter', json={
        'path': str(folder / 'dark.png'), 'kind': 'full'}).json['ok']
    look()
    choose(client, suggest_crops=False, suggest_brighter=False)
    look()

    # Exact copies are not cropped, and one photo is gone.
    (tmp_path / 'out').mkdir()
    first = choose(client)['photos'][0]
    (folder / first['name']).unlink()
    for topn in (1, 5):
        assert client.post('/api/export', json={
            'profile': 'originals', 'output': str(tmp_path / 'out'), 'topn': topn}).json['ok']
        wait_until_done(client, 'export')
        ask('/api/progress/export')

    monkeypatch.setattr(models, 'install', fail_with(ModelError('no connection')))
    assert client.post('/api/install/people').json == {'ok': True}
    wait_until_done(client, 'install')
    ask('/api/progress/install')

    seen = {route: fields_of(those) for route, those in answers.items()}
    wrong = [f'{route}: {text}' for route in {**RECORDED, **seen}
             for text in differences(RECORDED.get(route, ''), seen.get(route, {}))]
    assert not wrong, '\n'.join(wrong)


# ------------------------------------------------------------------ routes that no other test calls

def test_the_shortcuts(client, app, monkeypatch):
    card = {'path': '/card/DCIM/100CANON', 'brand': 'Canon'}
    monkeypatch.setattr(app, 'detect_sd_cards', lambda: [card])
    app.save_recent('/photos/1')
    app.save_recent('/photos/2')
    assert client.get('/api/shortcuts').json == {
        'sd': [card], 'recent': ['/photos/2', '/photos/1'],
        'rawpy': images.HAS_RAWPY, 'heif': images.HAS_HEIF}
