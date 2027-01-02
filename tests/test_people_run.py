"""A run with People Coverage on the command line, with a fake model."""

import json
import os
import re
import shlex
from pathlib import Path

import numpy as np
import pytest
from fake_faces import ColourModel, a_face, face_photo
from helpers import blurred, save, scene, selected

from curator import cli, decide, faces, images, measure, models
from curator.paths import data_folder
from curator.pipeline import Settings, run
from curator.workers import Stopped
from curator.store import open_store


@pytest.fixture
def folder(tmp_path):
    """Red is in several photos, blue and green in one, and blue is blurred there."""
    folder = tmp_path / 'photos'
    for i in range(4):
        face_photo(folder / f'view{i}.png', seed=10 + i)
    face_photo(folder / 'red1.png', 'red', seed=1)
    face_photo(folder / 'red2.png', 'red', seed=2)
    face_photo(folder / 'red3.png', 'red', seed=3)
    face_photo(folder / 'both.png', 'green', 'blue', seed=4, blurred=['blue'])
    save(folder / 'blurry.png', blurred(scene(5).convert('L')))
    return folder


def process(folder, model=None, watch=lambda *progress: None, **settings):
    with open_store() as store:
        return run(store, str(folder), Settings(**settings), watch, model)


# ------------------------------------------------------------------------------ the run

def test_without_people_coverage_nothing_looks_for_faces(folder, command, model, monkeypatch):
    before = command(folder, '--top', 3)
    monkeypatch.setattr(models, 'load', None)
    code, document, _ = command(folder, '--top', 3)
    assert code == 0 and document == before[1] and model.calls == 0
    assert document['people'] is None and document['settings']['people_coverage'] == 0
    assert command(folder, '--top', 3, '--people-coverage', 0) == before
    assert not any(p['detail'] for p in document['photos'])
    with open_store() as store:
        assert store._query("SELECT * FROM measurement WHERE step LIKE 'faces%'") == []


def test_everyone_appears(folder, command, model):
    _, standard, _ = command(folder, '--top', 4)
    code, document, err = command(folder, '--top', 4, '--people-coverage')
    assert code == 0 and document['people'] == {
        'found': 3, 'covered': 2, 'not_covered': 1, 'ignored': 0, 'reached': 1}
    assert 'People found: 3, covered: 2, not covered: 1. ' in err
    assert 'People who appear at least twice: 1.' in err
    chosen = selected(document)
    assert len(chosen) == 4 and 'both.png' in chosen
    assert sum(name.startswith('red') for name in chosen) >= 2
    for p in document['photos']:
        in_standard = p['name'] in selected(standard)
        if p['rank']:
            assert p['detail'] in (('',) if in_standard else ('', decide.FOR_COVERAGE))
        else:
            assert (p['reason'] == 'made room') == in_standard


def test_a_number(folder, command, model):
    code, document, err = command(folder, '--top', 6, '--people-coverage', 3)
    assert code == 0 and document['settings']['people_coverage'] == 3
    assert document['people'] == {
        'found': 3, 'covered': 2, 'not_covered': 1, 'ignored': 0, 'reached': 1}
    assert {'red1.png', 'red2.png', 'red3.png', 'both.png'} <= set(selected(document))
    assert 'People who appear at least 3 times: 1.' in err
    # The saved record has the same numbers, and not who it is.
    with open_store() as store:
        ((settings, message),) = store._query('SELECT settings, message FROM run')
    assert json.loads(settings)['people_coverage'] == 3
    assert message == document['message'] and 'at least 3 times: 1.' in message

    code, document, err = command(folder, '--top', 6, '--people-coverage', 1)
    assert document['people']['reached'] == document['people']['covered'] == 2
    assert 'at least' not in err


def test_without_a_number_it_means_two(folder, command, model):
    with_two = command(folder, '--top', 6, '--people-coverage', 2)
    assert with_two[1]['settings']['people_coverage'] == 2
    assert command(folder, '--top', 6, '--people-coverage') == with_two      # before --json
    assert command(folder, '--people-coverage', '--top', 6) == with_two


def test_the_folder_directly_after_the_option(folder, capsys, model):
    with pytest.raises(SystemExit) as end:
        cli.main(['run', '--people-coverage', str(folder)])
    said = capsys.readouterr().err
    assert end.value.code == 2 and model.calls == 0 and not data_folder().exists()
    assert f'{folder} is not a whole number from 0 to 10' in said


def test_a_second_run_measures_nothing(folder, command, model, monkeypatch):
    first = command(folder, '--people-coverage')
    calls = model.calls
    monkeypatch.setattr(images, 'imread_bgr', None)
    assert command(folder, '--people-coverage') == first and model.calls == calls == 9


@pytest.mark.parametrize('step', ['faces', 'sharpness'])
def test_a_stopped_run_continues(folder, model, step, one_at_a_time):
    def stop(now, done, total, photo):
        if (now, done) == (step, 2):
            raise Stopped
    with pytest.raises(Stopped):
        process(folder, model, stop, people_coverage=2)
    calls = model.calls
    assert calls == (2 if step == 'faces' else 9)
    result = process(folder, model, people_coverage=2)
    assert model.calls == 9 and result.coverage.people == 3
    assert process(folder, model, people_coverage=2) == result


def test_nobody_in_the_photos(tmp_path, command, model):
    for i in range(3):
        face_photo(tmp_path / 'photos' / f'{i}.png', seed=i)
    _, standard, _ = command(tmp_path / 'photos', '--top', 2)
    code, document, err = command(tmp_path / 'photos', '--top', 2, '--people-coverage')
    assert code == 0 and 'No people were found.' in err
    assert document['photos'] == standard['photos']
    assert document['people'] == {'found': 0, 'covered': 0, 'not_covered': 0, 'ignored': 0,
                                  'reached': 0}


def test_how_alike(folder, command, monkeypatch, model):
    """The same person is a bit different in each photo."""
    def someone(bgr):
        return [faces.Face(f.box, f.landmarks, f.pixels, f.confidence, vector(bgr))
                for f in ColourModel()(bgr) if len(ColourModel()(bgr)) == 1]

    def vector(bgr):
        v = [0.0] * 128
        v[0] = v[1 + int(bgr[0, 0].sum()) % 127] = 0.5 ** 0.5         # similarity 0.5
        return np.array(v, np.float32)
    monkeypatch.setattr(models, 'load', lambda entry: someone)
    counts = [command(folder, '--people-coverage', '--alike', alike)[1]['people']['found']
              for alike in (0.45, 0.55)]
    assert counts == [1, 3]


def test_a_photo_that_was_marked_blurry(folder, command, model):
    command(folder)
    with open_store() as store:
        store.set_mark(folder / 'both.png', 'blurry')
    _, document, _ = command(folder, '--people-coverage')
    assert 'both.png' not in selected(document)
    assert document['people'] == {'found': 3, 'covered': 1, 'not_covered': 2, 'ignored': 0,
                                  'reached': 1}


def test_a_photo_that_cannot_be_searched(folder, command, monkeypatch, model, one_at_a_time):
    """It is not reported as unreadable, because it has a score."""
    def fail_once(bgr):
        if not model.calls:
            model.calls = 1
            raise ValueError('an odd photo')
        return model(bgr)
    monkeypatch.setattr(models, 'load', lambda entry: fail_once)
    code, document, _ = command(folder, '--people-coverage')
    assert code == 0 and document['warnings'] == ['1 photo could not be searched for faces.']
    assert 'unreadable' not in document['counts']


def test_an_unreadable_photo(folder, command, model):
    (folder / 'broken.jpg').write_bytes(b'not a photo')
    code, document, _ = command(folder, '--people-coverage')
    assert code == 3 and document['warnings'] == [] and document['people']['found'] == 3


# --------------------------------------------------------------------- ignored people

def ignore(folder, *those):
    """Ignore faces like the page does, each a file name and a number. The model finds
    them in the order red, green, blue."""
    with open_store() as store:
        photos = {p.name: p for p in store.photos(folder, list(folder.iterdir()))}
        store.set_ignored([(photos[name], number) for name, number in those],
                          faces.CURRENT.step, faces.CURRENT.version, True)


RED = [('red1.png', 0), ('red2.png', 0), ('red3.png', 0)]
GREEN, BLUE = ('both.png', 0), ('both.png', 1)


def test_no_photo_is_chosen_for_ignored_people(folder, command, model):
    """The two who are in the photo with the lowest score."""
    face_photo(folder / 'both.png', 'green', 'blue', seed=19)
    assert 'both.png' in selected(command(folder, '--top', 4, '--people-coverage')[1])
    ignore(folder, GREEN, BLUE)
    code, document, err = command(folder, '--top', 4, '--people-coverage')
    assert code == 0 and document['people'] == {
        'found': 3, 'covered': 1, 'not_covered': 0, 'ignored': 2, 'reached': 1}
    assert 'People found: 3, covered: 1, not covered: 0, ignored: 2.' in err
    assert 'both.png' not in selected(document)
    ignore(folder, *RED[:2])                              # one face of red still counts
    assert command(folder, '--top', 4, '--people-coverage')[1] == document


def test_everyone_is_ignored(folder, command, model):
    _, standard, _ = command(folder, '--top', 4)
    command(folder, '--people-coverage')
    ignore(folder, GREEN, BLUE, *RED)
    code, document, err = command(folder, '--top', 4, '--people-coverage')
    assert code == 0 and document['photos'] == standard['photos']
    assert document['people'] == {'found': 3, 'covered': 0, 'not_covered': 0, 'ignored': 3,
                                  'reached': 0}
    assert 'People found: 3, all of them ignored.' in err and 'No people' not in err


# ------------------------------------------------------------------------- refusals

def test_without_the_models(folder, command, monkeypatch):
    monkeypatch.setattr(measure, '_STEPS', {})                # measuring would fail
    code, document, err = command(folder, '--people-coverage')
    assert code == 1 and faces.CURRENT.install in err and 'not installed' in err
    assert document['outcome'] == 'failed' and faces.CURRENT.install in document['message']
    assert not data_folder().exists()


def test_with_damaged_models(folder, command, monkeypatch):
    models.models_folder().mkdir(parents=True)
    path = models.models_folder() / faces.CURRENT.files[1].name
    path.write_bytes(b'damaged')
    monkeypatch.setattr(measure, '_STEPS', {})
    code, _, err = command(folder, '--people-coverage')
    assert code == 1 and str(path) in err and faces.CURRENT.install in err
    assert os.listdir(data_folder()) == ['models']


def test_alike_alone(folder, command):
    code, document, err = command(folder, '--alike', '0.5')
    assert (code, document) == (2, None) and '--people-coverage' in err


# ------------------------------------------------------------ who is in which photo

def test_the_results_do_not_say_who_is_in_a_photo(tmp_path, command, monkeypatch, model):
    """The two worst photos are chosen for one person, or for two different ones. Nothing
    but the numbers is different."""
    folder = tmp_path / 'photos'
    for i in range(7):
        save(folder / f'{i}.png', scene(i, (400, 300)))
    _, standard, _ = command(folder)
    worst = selected(standard)[-2:]
    pixels = [images.imread_bgr(str(folder / name), reduced=False) for name in worst]

    def chosen_for(*people):
        def find(bgr):
            return [a_face(who, (0.1, 0.1, 0.8, 0.8)) for who, those in zip(people, pixels)
                    if (bgr == those).all()]
        monkeypatch.setattr(models, 'load', lambda entry: find)
        code, document, _ = command(folder, '--people-coverage', '--top', 4)
        with open_store() as store:
            store.delete_measurements(faces.STEP_PREFIX)
            message, settings, decisions = store._query(
                'SELECT message, settings, decisions FROM run ORDER BY id')[-1]
        assert code == 0 and selected(document)[-2:] == worst
        record = json.loads(settings), json.loads(decisions)
        assert message == document.pop('message')
        return document.pop('people'), document, record

    numbers, *same = chosen_for('someone', 'someone')
    other_numbers, *different = chosen_for('someone', 'someone else')
    assert numbers == {'found': 1, 'covered': 1, 'not_covered': 0, 'ignored': 0, 'reached': 1}
    assert other_numbers == {'found': 2, 'covered': 2, 'not_covered': 0, 'ignored': 0,
                             'reached': 0}
    assert same == different
    details = {p['name']: p['detail'] for p in same[0]['photos'] if p['detail']}
    assert details == dict.fromkeys(worst, decide.FOR_COVERAGE)
    assert same[1][1] == same[0]['photos']


def test_the_results_do_not_say_who_is_ignored(tmp_path, command, monkeypatch, model):
    """All photos are selected, and one of them shows somebody who is ignored. It makes no
    difference which one."""
    folder = tmp_path / 'photos'
    for i in range(4):
        save(folder / f'{i}.png', scene(i, (400, 300)))
    monkeypatch.setattr(models, 'load', lambda entry: lambda bgr: [
        a_face(bgr[:9, :9].tobytes(), (0.1, 0.1, 0.8, 0.8))])       # another one in each photo
    command(folder, '--people-coverage')
    results = []
    for name in ('0.png', '3.png'):
        ignore(folder, (name, 0))
        code, document, err = command(folder, '--people-coverage')
        with open_store() as store:
            ((*record,),) = store._query('SELECT outcome, message, settings, decisions FROM run '
                                         'ORDER BY id DESC LIMIT 1')
            store._query('DELETE FROM ignored_face')
        assert code == 0 and document['people']['ignored'] == 1 and len(selected(document)) == 4
        results.append((document, err, record))
    assert results[0] == results[1]


# -------------------------------------------------------------------------- the README

def readme_commands():
    text = (Path(cli.__file__).parent.parent / 'README.md').read_text(encoding='utf-8')
    section = re.search(r'^### People Coverage$(.*?)^##', text, re.M | re.S)
    return [line for block in re.findall(r'```bash\n(.*?)```', section[1], re.S)
            for line in block.splitlines()]


def test_the_examples_in_the_readme(folder, tmp_path, model, capsys):
    folder.rename(tmp_path / 'Christmas')
    lines = readme_commands()
    assert any('--alike' in line for line in lines)
    for line in lines:
        words = shlex.split(line)
        assert words[:3] == ['python3', '-m', 'curator']
        assert cli.main([w.replace('~/Pictures', str(tmp_path)) for w in words[3:]]) == 0
