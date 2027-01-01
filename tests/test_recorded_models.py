"""What the models that are part of the app measure in drawn photos, as recorded values. A change
that gives other values needs a new version, or the app mixes old and new ones. The steps without
a model have theirs in test_measure.py."""

import ast
import base64
import hashlib
import importlib
import os
import pkgutil
from pathlib import Path

import cv2
import numpy as np
import pytest
from fake_faces import drawn_face
from helpers import save
from PIL import Image, ImageDraw, ImageFilter

import curator
from curator import bodies, faces, measure, models
from curator.paths import default_data_folder

ROOT = Path(__file__).resolve().parent.parent
WALL = (170, 150, 120)


# ------------------------------------------------------------------------- the drawn photos

def group():
    """Four faces: cut off at the edge, blurred, so far away that it is only found at the large
    size of _LONG_EDGES, and one that is turned a little."""
    photo = Image.new('RGB', (2400, 1800), WALL)
    photo.paste(drawn_face(400), (-120, 200))
    photo.paste(drawn_face(300).filter(ImageFilter.GaussianBlur(9)), (300, 1100))
    photo.paste(drawn_face(45), (1200, 700))
    photo.paste(drawn_face(200).rotate(10, Image.Resampling.BICUBIC, fillcolor=WALL), (1700, 1000))
    return photo


# About where these are: left, top, width and height in pixels. Fixed, so that how sharp they are
# doesn't depend on the model that finds them.
IN_GROUP = [(0, 273, 210, 365), (359, 1165, 190, 248), (1207, 709, 30, 38), (1728, 1034, 139, 187)]


def close_up():
    """A face that is only found at the small size of _LONG_EDGES."""
    photo = Image.new('RGB', (2400, 1900), WALL)
    photo.paste(drawn_face(1400), (500, 50))
    return photo


def tilted():
    """YuNet is only 0.86 sure of this face, so it doesn't count. With a limit of 0.8 it would."""
    photo = Image.new('RGB', (480, 400), (120, 150, 170))
    photo.paste(drawn_face(200).rotate(45, Image.Resampling.BICUBIC, fillcolor=(120, 150, 170)),
                (100, 40))
    return photo


def light_from_the_side():
    """It gets lighter from the middle to the edges, so that it matters which part counts as the
    face. The specks are lost the more the photo is reduced, so the size matters, too."""
    x, y = np.meshgrid(np.arange(1800) * 400 // 1800, np.arange(1350) * 300 // 1350)
    light = 40 + np.maximum(abs(x - 200), abs(y - 150)) * 4 // 5
    light[np.random.default_rng(1).integers(0, 10, light.shape) < 3] += 50
    return Image.fromarray((light[:, :, None] * (20, 17, 14) // 20).astype(np.uint8))


def draw_person(photo, left, top, size):
    """A drawing that NanoDet takes for a person, `size` pixels high and half as wide."""
    k, draw = size / 800, ImageDraw.Draw(photo)

    def shape(colour, *points):
        draw.polygon([(left + (200 + x) * k, top + y * k) for x, y in points], fill=colour)
    shirt, trousers, skin = (60, 90, 160), (40, 45, 70), (224, 172, 140)
    shape(trousers, (-62, 410), (62, 410), (70, 760), (18, 760), (0, 480), (-18, 760), (-70, 760))
    for side in (-1, 1):
        shape((30, 25, 25), (side * 12, 755), (side * 85, 755), (side * 85, 785), (side * 12, 785))
        shape((51, 76, 136), (side * 88, 202), (side * 125, 380), (side * 95, 385),
              (side * 62, 240))
        shape(skin, (side * 125, 380), (side * 120, 510), (side * 95, 510), (side * 95, 385))
    shape(shirt, (-25, 175), (25, 175), (90, 205), (70, 430), (-70, 430), (-90, 205))
    shape(skin, (-18, 145), (18, 145), (18, 190), (-18, 190))
    head = drawn_face(round(150 * k))
    oval = Image.new('L', head.size, 0)
    ImageDraw.Draw(oval).ellipse((head.width * .09, head.height * .02, head.width * .91,
                                  head.height * .98), fill=255)
    photo.paste(head, (round(left + 125 * k), round(top)), oval)


def outdoors(size):
    photo = Image.new('RGB', size, (185, 195, 205))
    ImageDraw.Draw(photo).rectangle((0, size[1] * 7 // 8, *size), fill=(140, 130, 115))
    return photo


def two_people():
    photo = outdoors((2400, 1600))
    draw_person(photo, 300, 100, 1400)
    draw_person(photo, 1500, 500, 900)
    return photo.filter(ImageFilter.GaussianBlur(2))


def behind_a_wall():
    """NanoDet is only 0.33 sure of this person, who doesn't count. With a limit of 0.3, they
    would."""
    photo = outdoors((1248, 936))
    draw_person(photo, 600, 60, 830)
    ImageDraw.Draw(photo).rectangle((0, 475, 1248, 936), fill=(120, 70, 55))
    return photo


PHOTOS = {'group': group, 'close-up': close_up, 'tilted': tilted, 'light': light_from_the_side,
          'two people': two_people, 'wall': behind_a_wall}


@pytest.fixture(scope='module')
def photo(tmp_path_factory):
    """The file of a drawn photo."""
    folder = tmp_path_factory.mktemp('drawn')

    def path(name):
        file = folder / f'{name}.png'
        return file if file.exists() else save(file, PHOTOS[name]())
    return path


# ------------------------------------------------------------------------ the recorded values

# From left to right.
GROUP = [
    {'box': [0.0, 0.15192, 0.08752, 0.20254],
     'landmarks': [0.00903, 0.22542, 0.06002, 0.22757, 0.03237, 0.26352, 0.01018, 0.29464, 0.05509,
                   0.29779],
     'pixels': 210, 'confidence': 0.9225},
    {'box': [0.14963, 0.64722, 0.07907, 0.13785],
     'landmarks': [0.17186, 0.70164, 0.20535, 0.70386, 0.18624, 0.73149, 0.17311, 0.74779, 0.20126,
                   0.74994],
     'pixels': 189, 'confidence': 0.9174},
    {'box': [0.50299, 0.3938, 0.01247, 0.02123],
     'landmarks': [0.50627, 0.40231, 0.51255, 0.40238, 0.50935, 0.40642, 0.50683, 0.40944, 0.51168,
                   0.40971],
     'pixels': 29, 'confidence': 0.9186},
    {'box': [0.71985, 0.57416, 0.05781, 0.10393],
     'landmarks': [0.73421, 0.62004, 0.76146, 0.61328, 0.75067, 0.64025, 0.74291, 0.65436, 0.76545,
                   0.64903],
     'pixels': 138, 'confidence': 0.9132},
]
FACES = {'group': GROUP, 'close-up': [
    {'box': [0.30418, 0.17841, 0.40423, 0.60898],
     'landmarks': [0.43113, 0.41411, 0.59515, 0.41692, 0.51862, 0.53981, 0.4391, 0.62389, 0.57505,
                   0.62559],
     'pixels': 970, 'confidence': 0.9254},
], 'tilted': []}
# The second face is blurred.
SHARPNESS = {'group': [91.6, 20.3, 941.4, 186.3]}
LIGHTNESS = {'light': {'faces': [29.6], 'rest': 64.06}}
BODIES = {
    'two people': {'size': [2400, 1600], 'boxes': [
        [0.17936, 0.05649, 0.18422, 0.86145],
        [0.65537, 0.31797, 0.12627, 0.54706]]},
    'wall': {'size': [1248, 936], 'boxes': []},
}
FINDER, CURRENT = 'faces:found:yunet-2026may', 'faces:yunet-2026may+sface-2021dec'
RECORDED = {
    FINDER: FACES, FINDER + ':sharpness': SHARPNESS, FINDER + ':lightness': LIGHTNESS,
    CURRENT: FACES, CURRENT + ':sharpness': SHARPNESS, CURRENT + ':lightness': LIGHTNESS,
    'bodies:nanodet-2022nov': BODIES,
}
# What the model that tells faces apart says about the face in 'close-up', in thousandths.
VECTOR = [
    9, -60, 183, 93, 56, 143, 66, 10, -83, -30, 99, 166, 87, 17, 2, -25, -85, -105, 5, 52, -140,
    -16, 31, -91, -228, 102, -9, -169, -125, 36, 146, -175, 28, 100, -51, 66, 194, 95, 16, 44, 83,
    142, 183, 22, 54, -188, -13, -4, 95, 44, 97, 100, -2, 22, 177, -5, -36, 61, -62, -56, 2, 53,
    -103, -70, 34, -24, -42, -33, 108, -139, -181, -65, 74, 28, -34, 22, -33, -84, -211, -26, 76,
    -67, 8, -67, 8, 6, -59, -31, -88, 9, -17, 192, 63, 58, 60, -64, -28, 46, -66, -101, -49, 33,
    -81, -36, 28, -8, 26, 33, -7, -236, 64, -78, -76, -14, -61, 10, -7, -84, -121, 134, -86, 13,
    19, -66, 84, -107, -111, -15]
# The start of the SHA-256 of the pixels of each drawing. Only looked at if a value differs, to say
# why: a system that draws a pixel in another way can still measure the same.
DRAWN = {'group': '6ca7a72f21d1df7d', 'close-up': '85408f8554056b28', 'tilted': 'f4efd93288ab93b7',
         'light': '365bed9e93dd2120', 'two people': 'd68c9275842ce68d', 'wall': '83a77a560d1740e5'}


# ------------------------------------------------------------------------------- comparing them

# Processors and builds of OpenCV round differently, in the networks and when a photo is reduced. To
# see how much that can matter, every pixel was changed at random by up to 1 of 255: that moved a
# face by up to 0.3% of its width and a body by 0.02% of the photo, and YuNet was up to 0.0005 more
# or less sure. Each tolerance is at least three times that. Sharpness and lightness were the same
# on ARM and on x86, so theirs only has to be smaller than what a changed constant does.
#
# So these tests do NOT notice:
# - another way to reduce a photo for the models, such as INTER_LINEAR: what that changes is within
#   the tolerances;
# - another limit for how much two finds can overlap: no drawing has finds that do;
# - a small change of how sure a model has to be: a limit lowered by less than about 0.04 for faces
#   or 0.02 for bodies. A higher one is noticed from about 0.015 more for faces, but for bodies not
#   even at 0.6, because NanoDet is that sure of the two people.

def same_faces(found, expected):
    return len(found) == len(expected) and all(
        face.keys() == known.keys()
        and face['box'] + face['landmarks'] == pytest.approx(
            known['box'] + known['landmarks'], abs=0.01 * known['box'][2])
        and face['pixels'] == pytest.approx(known['pixels'], rel=0.01, abs=1)
        and face['confidence'] == pytest.approx(known['confidence'], abs=0.005)
        for face, known in zip(found, expected))


def same_sharpness(found, expected):
    return found == pytest.approx(expected, rel=0.02)


def same_lightness(found, expected):
    return (found.keys() == expected.keys()
            and found['rest'] == pytest.approx(expected['rest'], abs=0.1)
            and found['faces'] == pytest.approx(expected['faces'], abs=0.1))


def same_bodies(found, expected):
    return (found.keys() == expected.keys() and found['size'] == expected['size']
            and len(found['boxes']) == len(expected['boxes'])
            and all(box == pytest.approx(known, abs=0.002)
                    for box, known in zip(found['boxes'], expected['boxes'])))


def changed(step, values, version, name):
    """What to do if the values for the drawing `name` are not the recorded ones."""
    drawn = hashlib.sha256(PHOTOS[name]().tobytes()).hexdigest()[:16]
    other_drawing = '' if drawn == DRAWN.get(name) else (
        f'The drawing `{name}` itself is not the recorded one any more, for example after an '
        'upgrade of Pillow, which draws it. If nothing else changed, record the values again, and '
        f"'{drawn}' in DRAWN, without a new version. Otherwise: ")
    ignored = '' if step != faces.CURRENT.step else (
        ' A new version of faces.CURRENT also makes every face that the user ignored count again, '
        "and the app doesn't say so.")
    return (f'{other_drawing}The step `{step}` measures something else than before: {values}. If '
            f'that is on purpose, raise {version}, or the app mixes old and new values.{ignored} '
            'Then record the new values here.')


# ------------------------------------------------------------------------------------ measuring

def find_faces(model, path):
    values, complete = faces.measuring(model)(path)
    assert complete
    return sorted(values, key=lambda face: face['box'])


def version_of(entry, module):
    """What to raise if the model of an entry finds something else."""
    names = [name for name, value in vars(module).items() if value is entry]
    # Where it is made, which is only CURRENT or FINDER itself if it has no name of its own.
    name = min(names, key=('CURRENT', 'FINDER').__contains__, default=entry.id)
    return f'`version` of {name} in {module.__name__.replace(".", "/")}.py'


class NoRecogniser:
    """In place of the model that tells faces apart, which isn't part of the app."""

    def setInput(self, face):
        pass

    def forward(self):
        return np.ones((1, 128), np.float32)


@pytest.mark.parametrize('name', FACES)
def test_the_faces_that_are_found(photo, name):
    values = find_faces(models.load(faces.FINDER), photo(name))
    assert same_faces(values, RECORDED[faces.FINDER.step][name]), changed(
        faces.FINDER.step, values, version_of(faces.FINDER, faces), name)


@pytest.mark.parametrize('name', FACES)
def test_the_faces_that_people_finds(photo, name, monkeypatch):
    """Where they are. That needs only what is part of the app."""
    monkeypatch.setattr(cv2.dnn, 'readNetFromONNX', lambda content: NoRecogniser())
    entry = faces.CURRENT
    model = entry.load({file.name: models._read_included(file) if file.included else b''
                        for file in entry.files})
    values = find_faces(model, photo(name))
    assert all(face.pop('vector') for face in values)
    assert same_faces(values, RECORDED[entry.step][name]), changed(
        entry.step, values, version_of(entry, faces), name)


def test_what_tells_faces_apart(photo):
    """Never downloaded for this: only where the app has it, or in PHOTOCURATOR_TEST_MODELS."""
    folder = Path(os.environ.get('PHOTOCURATOR_TEST_MODELS') or default_data_folder() / 'models')
    entry, contents = faces.CURRENT, {}
    for file in entry.files:
        try:
            contents[file.name] = (models.INCLUDED if file.included else folder).joinpath(
                file.name).read_bytes()
        except OSError:
            pytest.skip(f'{file.title}, is not installed, so what it says is not compared')
    (face,) = find_faces(entry.load(contents), photo('close-up'))
    vector = np.frombuffer(base64.b64decode(face['vector']), '<f4')
    known = np.array(VECTOR)
    alike = vector @ known / np.linalg.norm(known) if vector.shape == known.shape else 0
    assert alike > 0.999, changed(entry.step, (vector * 1000).round().astype(int).tolist(),
                                  version_of(entry, faces), 'close-up')


def a_face(left, top, width, height):
    return faces.Face(box=(left, top, width, height), landmarks=(0.5,) * 10, pixels=100,
                      confidence=1)


@pytest.mark.parametrize('entry', [faces.FINDER, faces.CURRENT], ids=['finder', 'current'])
def test_how_sharp_faces_are(photo, entry):
    those = [a_face(x / 2400, y / 1800, w / 2400, h / 1800) for x, y, w, h in IN_GROUP]
    values, complete = faces.measuring_sharpness(those)(photo('group'))
    assert complete and same_sharpness(values, RECORDED[entry.sharpness_step]['group']), changed(
        entry.sharpness_step, values, '_SHARPNESS_VERSION in curator/faces.py', 'group')


@pytest.mark.parametrize('entry', [faces.FINDER, faces.CURRENT], ids=['finder', 'current'])
def test_how_light_faces_are(photo, entry):
    values, complete = faces.measuring_lightness([a_face(0.3, 0.2, 0.4, 0.6)])(photo('light'))
    assert complete and same_lightness(values, RECORDED[entry.lightness_step]['light']), changed(
        entry.lightness_step, values, '_LIGHTNESS_VERSION in curator/faces.py', 'light')


@pytest.mark.parametrize('name', BODIES)
def test_the_bodies_that_are_found(photo, name):
    entry = bodies.CURRENT
    values, complete = bodies.measuring(models.load(entry))(photo(name))
    values['boxes'].sort()
    assert complete and same_bodies(values, RECORDED[entry.step][name]), changed(
        entry.step, values, version_of(entry, bodies), name)


# ----------------------------------------------------------------------------------- every step

def is_entry(value):
    """Whether it names steps of its own, as an Entry in faces.py or bodies.py does: it has a
    property `step`, and a version. Other things can have a `step` that is none of these."""
    return isinstance(getattr(type(value), 'step', None), property) and hasattr(value, 'version')


def steps_of_entries():
    """{the name of a step: where it is from} for every entry in curator/: each of its properties
    that is called `step` or `…_step`."""
    found = {}
    for name in [info.name for info in pkgutil.iter_modules(curator.__path__)]:
        if name != '__main__':                       # it starts the command line
            for value in vars(importlib.import_module(f'curator.{name}')).values():
                for field in dir(type(value)) if is_entry(value) else ():
                    if field.endswith('step') and isinstance(getattr(type(value), field), property):
                        found[getattr(value, field)] = f'{field} in curator/{name}.py'
    return found


def recorded_without_a_model():
    """The steps in RECORDED of test_measure.py. Read from its source, because no test file imports
    another: test_architecture.py checks that."""
    source = (ROOT / 'tests' / 'test_measure.py').read_text(encoding='utf-8')
    steps = set()
    for node in ast.parse(source).body:
        names = getattr(node, 'targets', [getattr(node, 'target', None)])    # or with a type
        if any(getattr(name, 'id', None) == 'RECORDED' for name in names):
            try:
                steps |= {step for step, _ in map(ast.literal_eval, node.value.keys)}
            except (AttributeError, TypeError, ValueError):
                steps = set()
                break
    assert steps, (
        'This test can\'t read which steps have a recorded value in tests/test_measure.py. It reads '
        "the source: RECORDED = {('cull', 'png'): …}, where each key is the name of a step and a "
        'kind of photo, both written out. Write it like that again, or correct '
        'recorded_without_a_model() in tests/test_recorded_models.py.')
    return steps


def test_every_step_has_a_recorded_value():
    steps = {**steps_of_entries(), **dict.fromkeys([*measure.VERSIONS, *measure._STEPS],
                                                   'VERSIONS in curator/measure.py')}
    recorded = recorded_without_a_model() | set(RECORDED)
    missing = {step: where for step, where in steps.items() if step not in recorded}
    assert not missing, (
        f'These steps have no recorded value: {missing}. Without one, nothing notices that a step '
        'measures something else and needs a new version. Add it to RECORDED, with a test that '
        'compares it: in tests/test_measure.py, or here if it needs a model.')
    assert recorded == set(steps), (
        f'No step has these names any more: {sorted(recorded - set(steps))}. If one was renamed, '
        'what users have saved under the old name is lost. If it was removed, remove its recorded '
        'value.')


# Functions that save what a step measured, and which of their arguments is its name.
SAVING = {'measure': 2, '_try': 1, '_measure_each': 1, 'save_measurement': 1}


def last_name(code):
    return getattr(code, 'attr', getattr(code, 'id', ''))


def saving(call):
    """The name in SAVING of the function that is called, or None. `measure` is a common name, so
    only `measure(…)` and `measure.measure(…)` count, and not `ruler.measure(…)`."""
    name = last_name(call.func)
    if name == 'measure' and isinstance(call.func, ast.Attribute):
        return name if last_name(call.func.value) == 'measure' else None
    return name if name in SAVING else None


def named_step(call, place):
    """What a call gives as the name of the step, in a list. It is empty if that can't be seen,
    because it is in `*how` or `**how`."""
    before = call.args[:place + 1]
    if any(isinstance(value, ast.Starred) for value in before):
        before = []
    return before[place:] + [option.value for option in call.keywords if option.arg == 'step']


def test_no_step_is_named_where_it_is_measured():
    """Or the test above wouldn't know it. Accepted limits: a variable `step` can have any name, and
    so can what is in `*how`. And a new function that saves, under a name that isn't in SAVING,
    can't be seen: add it there."""
    def is_known(step):
        if isinstance(step, ast.Constant):
            return step.value in measure.VERSIONS
        return last_name(step).endswith('step')
    wrong, seen = [], set()
    for file in (*ROOT.glob('*.py'), *ROOT.glob('curator/*.py'), *ROOT.glob('web/*.py')):
        for node in ast.walk(ast.parse(file.read_text(encoding='utf-8'))):
            name = saving(node) if isinstance(node, ast.Call) else None
            if name:
                seen.add(name)
                wrong += [f'{file.name}, line {node.lineno}: {ast.unparse(step)}'
                          for step in named_step(node, SAVING[name]) if not is_known(step)]
    assert seen == set(SAVING), (
        f'Nothing calls these functions any more: {sorted(set(SAVING) - seen)}. If one was renamed '
        'or replaced, update SAVING in tests/test_recorded_models.py, or this test no longer sees '
        'the steps that it is called with. If it was removed, remove it there.')
    assert not wrong, (
        f'These calls measure a step that the tests for recorded values do not know: {wrong}. '
        'Name it in VERSIONS in curator/measure.py or, if it needs a model, in a property called '
        '`step` or `…_step` of its Entry, as in curator/faces.py.')
