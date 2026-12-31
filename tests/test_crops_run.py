"""Suggestions and accepted crops on the command line, with fake models."""

import json
import re
import shutil
from pathlib import Path

import pytest
import test_people_run
from fake_faces import distant_photo
from helpers import save, scene
from PIL import Image
from test_people_run import selected

from curator import bodies, cli, faces, images, measure, models
from curator.folders import list_images
from curator.paths import data_folder
from curator.store import open_store

command = test_people_run.command            # the fixture


@pytest.fixture
def folder(tmp_path, body_model):
    """Two photos with distant people, one with someone near, and two without anybody."""
    folder = tmp_path / 'photos'
    distant_photo(folder / 'far1.png', 'red', seed=1)
    distant_photo(folder / 'far2.png', 'red', 'green', seed=2)
    distant_photo(folder / 'near.png', 'blue', seed=3, size=(700, 300), start=300)
    for i in range(2):
        save(folder / f'view{i}.png', scene(10 + i, (400, 300)).convert('L'))
    return folder


def crops_in(document):
    return {p['name']: p['crop'] for p in document['photos'] if p['crop']}


def accept(folder, name, box):
    with open_store() as store:
        photos = {p.name: p for p in store.photos(folder, list_images(folder))}
        store.set_crop(photos[name], box)


def test_suggestions(folder, command, tmp_path, body_model):
    (tmp_path / 'out').mkdir()
    code, document, err = command(folder, '--suggest-crops', '--output', tmp_path / 'out')
    assert code == 0 and crops_in(document) == {'far1.png': 'suggested', 'far2.png': 'suggested'}
    assert document['counts']['crops suggested'] == 2 and document['counts']['crops accepted'] == 0
    assert 'With a suggestion for a crop: 2.' in err and body_model.calls == 2
    for path in Path(document['export']['folder']).glob('*far*'):
        assert Image.open(path).size == (1200, 900)                  # nothing is accepted


def test_only_selected_photos_are_searched(folder, command, model, body_model):
    _, everything, _ = command(folder)
    _, document, _ = command(folder, '--suggest-crops', '--suggest-brighter', '--top', 4)
    top = selected(document)
    assert top == selected(everything)[:4] and model.calls == 4
    assert body_model.calls == len({'far1.png', 'far2.png'} & set(top)) > 0
    command(folder, '--suggest-crops', '--top', 5)
    assert model.calls == 5 and body_model.calls == 2               # only the new one


def test_only_selected_photos_are_searched_with_people_coverage(folder, command, model, body_model):
    _, document, _ = command(folder, '--suggest-crops', '--people-coverage', '--top', 1)
    assert model.calls == 5                                         # People needs all of them
    assert body_model.calls == len({'far1.png', 'far2.png'} & set(selected(document))) < 2


def test_only_selected_photos_are_reported(folder, command):
    _, document, err = command(folder, '--suggest-crops', '--top', 1)
    (name,) = selected(document)
    assert set(crops_in(document)) <= {name}
    assert document['counts']['crops suggested'] == len(crops_in(document))


def test_no_suggestions(tmp_path, command, body_model):
    for i in range(2):
        save(tmp_path / 'photos' / f'{i}.png', scene(i, (400, 300)).convert('L'))
    code, document, err = command(tmp_path / 'photos', '--suggest-crops')
    assert code == 0 and crops_in(document) == {} and body_model.calls == 0
    assert 'With a suggestion for a crop: 0.' in err


def test_the_same_selection_with_and_without(folder, command):
    _, without, _ = command(folder, '--top', 3)
    _, with_it, _ = command(folder, '--top', 3, '--suggest-crops')
    for p in with_it['photos']:
        p['crop'] = None
    assert with_it['photos'] == without['photos']


def test_without_the_option_nothing_is_measured(folder, command, body_model, model, monkeypatch):
    monkeypatch.setattr(models, 'load', None)
    code, document, err = command(folder)
    assert code == 0 and crops_in(document) == {} and 'crop' not in err
    assert not any('crop' in key for key in document['counts'])
    assert body_model.calls == model.calls == 0


def test_an_accepted_crop_applies_without_the_option(folder, command, tmp_path, monkeypatch):
    command(folder, '--suggest-crops')
    accept(folder, 'far1.png', (0.25, 0, 0.5, 1))
    monkeypatch.setattr(models, 'load', None)
    (tmp_path / 'out').mkdir()
    code, document, err = command(folder, '--output', tmp_path / 'out')
    assert code == 0 and crops_in(document) == {'far1.png': 'accepted'}
    assert 'With a crop that you accepted: 1.' in err
    sizes = {p.name[4:]: Image.open(p).size for p in Path(document['export']['folder']).iterdir()}
    assert sizes['far1.jpg'] == (600, 900) and sizes['far2.jpg'] == (1200, 900)
    _, document, err = command(folder, '--output', tmp_path / 'out', '--profile', 'originals')
    ((name, note),) = [n.values() for n in document['export']['notes']]
    assert name == 'far1.png' and 'not applied' in note


def test_an_accepted_and_a_suggested_one(folder, command):
    command(folder)
    accept(folder, 'far1.png', (0.25, 0, 0.5, 1))
    _, document, err = command(folder, '--suggest-crops')
    assert crops_in(document) == {'far1.png': 'accepted', 'far2.png': 'suggested'}
    assert 'accepted: 1.' in err and 'suggestion for a crop: 1.' in err


def test_the_list_says_which(folder, capsys):
    capsys.readouterr()
    assert cli.main(['run', str(folder), '--suggest-crops']) == 0
    out = capsys.readouterr().out
    assert re.search(r'far1\.png  \(crop suggested\)$', out, re.M)
    assert re.search(r'near\.png$', out, re.M)


def test_the_results_do_not_say_where_people_are(folder, command):
    _, document, _ = command(folder, '--suggest-crops')
    with open_store() as store:
        ((record,),) = store._query('SELECT decisions FROM run')
        ((settings,),) = store._query('SELECT settings FROM run')
        assert store._query("SELECT count(*) FROM measurement WHERE step LIKE 'bodies%'") == [(2,)]
    assert json.loads(record) == document['photos'] and json.loads(settings)['suggest_crops']
    assert not any(word in json.dumps(document).lower() for word in ('box', 'bodies', 'zoom'))


def test_a_second_run_measures_nothing(folder, command, model, body_model, monkeypatch):
    first = command(folder, '--suggest-crops')
    calls = model.calls, body_model.calls
    monkeypatch.setattr(images, 'imread_bgr', None)
    assert command(folder, '--suggest-crops') == first
    assert (model.calls, body_model.calls) == calls


def test_with_people_coverage_faces_are_found_once(folder, command, model):
    code, document, _ = command(folder, '--suggest-crops', '--people-coverage')
    assert code == 0 and model.calls == 5 and len(crops_in(document)) == 2
    assert document['people']['found'] == 3


def test_a_photo_that_cannot_be_searched(folder, command, monkeypatch, body_model, model):
    def fails(bgr):
        raise ValueError('an odd photo')
    monkeypatch.setattr(models, 'load', lambda entry: fails if entry is bodies.CURRENT else model)
    code, document, _ = command(folder, '--suggest-crops')
    assert code == 0 and crops_in(document) == {} and 'unreadable' not in document['counts']
    (warning,) = document['warnings']
    assert warning.startswith('2 photos could not be searched for whole bodies')


# ------------------------------------------------------------------------- refusals

@pytest.fixture
def included(tmp_path, monkeypatch):
    """A copy of the model files that are part of the app, for tests that damage them."""
    folder = shutil.copytree(models.INCLUDED, tmp_path / 'included')
    monkeypatch.setattr(models, 'INCLUDED', folder)
    return folder


def test_without_people_recognition(tmp_path, command):
    """With the real models, in a photo without people."""
    save(tmp_path / 'photos' / 'a.png', scene(1))
    code, document, err = command(tmp_path / 'photos', '--suggest-crops')
    assert code == 0 and 'With a suggestion for a crop: 0.' in err
    assert not models.models_folder().exists()


@pytest.mark.parametrize('entry', [faces.FINDER, bodies.CURRENT], ids=['faces', 'bodies'])
def test_with_a_damaged_model(tmp_path, command, monkeypatch, included, entry):
    save(tmp_path / 'photos' / 'a.png', scene(1))
    (included / entry.files[0].name).write_bytes(b'damaged')
    monkeypatch.setattr(measure, '_STEPS', {})                # measuring would fail
    code, document, err = command(tmp_path / 'photos', '--suggest-crops')
    assert code == 1 and document['outcome'] == 'failed'
    assert entry.files[0].name in err and 'Download Photo Curator again.' in err
    assert 'Crop suggestions' in err and 'models install' not in err
    assert not data_folder().exists()


def test_with_people_coverage_but_without_people_recognition(tmp_path, command, monkeypatch):
    save(tmp_path / 'photos' / 'a.png', scene(1))
    monkeypatch.setattr(measure, '_STEPS', {})
    code, _, err = command(tmp_path / 'photos', '--suggest-crops', '--people-coverage')
    assert code == 1 and "People Coverage can't be used" in err and 'Crop suggestions' not in err
    assert faces.CURRENT.install in err
