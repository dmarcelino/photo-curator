"""Suggestions for brighter versions on the command line, with a fake model."""

import json
import re
import shutil
from pathlib import Path

import numpy as np
import pytest
import test_people_run
from fake_faces import body_entry, dark_photo, distant_photo, face_photo
from helpers import save, scene
from PIL import Image
from test_brighter_page import marks as brighter_marks
from test_crops_page import marks as crop_marks
from test_people_coverage_page import god_mode as up_to_rank, names, start
from test_people_run import selected

from curator import bodies, cli, faces, images, measure, models
from curator.brighter import Brighter
from curator.folders import list_images
from curator.paths import data_folder
from curator.store import open_store

command = test_people_run.command            # the fixture


@pytest.fixture
def folder(tmp_path, model):
    """Two photos with dark faces, one with a light face, and two without anybody."""
    folder = tmp_path / 'photos'
    dark_photo(folder / 'dark1.png', 'shadow', seed=1)
    dark_photo(folder / 'dark2.png', 'dusk', seed=2)
    dark_photo(folder / 'light.png', 'yellow', seed=3)
    for i in range(2):
        face_photo(folder / f'view{i}.png', seed=10 + i)
    return folder


def brighter_in(document):
    return {p['name']: p['brighter'] for p in document['photos'] if p['brighter']}


def accept(folder, name, how=Brighter(1.0, -6.0, -0.6)):
    with open_store() as store:
        photos = {p.name: p for p in store.photos(folder, list_images(folder))}
        store.set_brighter(photos[name], how)


def lightness_rows():
    with open_store() as store:
        return store._query("SELECT * FROM measurement WHERE step LIKE '%lightness'")


def brightness(path):
    return np.asarray(Image.open(path), np.float32).mean()


def test_suggestions(folder, command, tmp_path):
    (tmp_path / 'out').mkdir()
    code, document, err = command(folder, '--suggest-brighter', '--output', tmp_path / 'out')
    assert code == 0
    assert brighter_in(document) == {'dark1.png': 'suggested', 'dark2.png': 'suggested'}
    counts = document['counts']
    assert counts['brighter suggested'] == 2 and counts['brighter accepted'] == 0
    assert not any('crop' in key for key in counts)
    assert 'With a suggestion for a brighter version: 2. To review them, use the page.' in err
    (exported,) = Path(document['export']['folder']).glob('*dark1*')
    assert abs(brightness(exported) - brightness(folder / 'dark1.png')) < 1  # nothing is accepted


def test_only_selected_photos_are_reported(folder, command):
    _, document, _ = command(folder, '--suggest-brighter', '--top', 1)
    (name,) = selected(document)
    assert set(brighter_in(document)) <= {name}
    assert document['counts']['brighter suggested'] == len(brighter_in(document))


def test_no_suggestions(tmp_path, command, model):
    for i in range(2):
        save(tmp_path / 'photos' / f'{i}.png', scene(i, (400, 300)).convert('L'))
    code, document, err = command(tmp_path / 'photos', '--suggest-brighter')
    assert code == 0 and brighter_in(document) == {} and lightness_rows() == []
    assert 'With a suggestion for a brighter version: 0.' in err and 'use the page' not in err


def test_the_same_selection_with_and_without(folder, command):
    _, without, _ = command(folder, '--top', 3)
    _, with_it, _ = command(folder, '--top', 3, '--suggest-brighter')
    for p in with_it['photos']:
        p['brighter'] = None
    assert with_it['photos'] == without['photos']


def test_without_the_option_nothing_is_measured(folder, command, model, monkeypatch):
    monkeypatch.setattr(models, 'load', None)
    code, document, err = command(folder)
    assert code == 0 and brighter_in(document) == {} and 'brighter' not in err
    assert not any('brighter' in key for key in document['counts'])
    assert model.calls == 0 and lightness_rows() == []


def test_an_accepted_version_applies_without_the_option(folder, command, tmp_path, monkeypatch):
    (tmp_path / 'out').mkdir()
    _, before, _ = command(folder, '--output', tmp_path / 'out')
    accept(folder, 'dark1.png')
    monkeypatch.setattr(models, 'load', None)
    code, document, err = command(folder, '--output', tmp_path / 'out')
    assert code == 0 and brighter_in(document) == {'dark1.png': 'accepted'}
    assert 'With a brighter version that you accepted: 1.' in err
    old, new = ({p.name[4:]: p for p in Path(d['export']['folder']).iterdir()}
                for d in (before, document))
    assert {n for n in new if new[n].read_bytes() != old[n].read_bytes()} == {'dark1.jpg'}
    assert brightness(new['dark1.jpg']) > brightness(old['dark1.jpg'])
    _, document, _ = command(folder, '--output', tmp_path / 'out', '--profile', 'originals')
    ((name, note),) = [n.values() for n in document['export']['notes']]
    assert name == 'dark1.png' and 'not brightened' in note


def test_an_accepted_and_a_suggested_one(folder, command):
    command(folder)
    accept(folder, 'dark1.png')
    _, document, err = command(folder, '--suggest-brighter')
    assert brighter_in(document) == {'dark1.png': 'accepted', 'dark2.png': 'suggested'}
    assert 'accepted: 1.' in err and 'suggestion for a brighter version: 1.' in err


def test_a_photo_that_is_kept_as_it_is_is_not_reported(folder, command):
    command(folder)
    accept(folder, 'dark1.png', None)
    _, document, err = command(folder, '--suggest-brighter')
    assert brighter_in(document) == {'dark2.png': 'suggested'}
    assert document['counts']['brighter suggested'] == 1 and 'version: 1.' in err
    accept(folder, 'dark2.png', None)
    _, document, err = command(folder, '--suggest-brighter')
    assert brighter_in(document) == {} and 'use the page' not in err


def test_the_list_says_which(folder, capsys):
    capsys.readouterr()
    assert cli.main(['run', str(folder), '--suggest-brighter']) == 0
    out = capsys.readouterr().out
    assert re.search(r'dark1\.png  \(brighter version suggested\)$', out, re.M)
    assert re.search(r'light\.png$', out, re.M)


def test_the_results_do_not_say_how_light_a_face_is(folder, command):
    _, document, _ = command(folder, '--suggest-brighter')
    with open_store() as store:
        ((record,),) = store._query('SELECT decisions FROM run')
        ((settings,),) = store._query('SELECT settings FROM run')
    assert len(lightness_rows()) == 3
    assert json.loads(record) == document['photos'] and json.loads(settings)['suggest_brighter']
    assert {p['brighter'] for p in document['photos']} == {None, 'suggested'}
    assert not any(word in json.dumps(document).lower()
                   for word in ('lightness', 'stops', 'rest', 'box'))


@pytest.mark.parametrize('top', [2, 5, 50])
def test_the_same_suggestions_as_on_the_page(folder, command, client, model, body_model, top):
    distant_photo(folder / 'far.png', 'yellow', seed=1)             # the last one that is ranked
    _, document, _ = command(folder, '--suggest-brighter', '--suggest-crops', '--top', top)
    calls = model.calls, body_model.calls
    up_to_rank(client, folder, topn=top)
    page = start(client, 'finish', folder, suggest_crops=True, suggest_brighter=True)
    assert names(page) == selected(document)
    assert set(brighter_marks(page)) == set(brighter_in(document))
    assert set(crop_marks(page)) == {p['name'] for p in document['photos'] if p['crop']} == (
        {'far.png'} if top == 50 else set())
    assert (model.calls, body_model.calls) == calls                 # and the same photos


def test_a_second_run_measures_nothing(folder, command, model, monkeypatch):
    first = command(folder, '--suggest-brighter')
    calls = model.calls
    monkeypatch.setattr(images, 'imread_bgr', None)
    monkeypatch.setattr(faces, 'upright_in_srgb', None)
    assert command(folder, '--suggest-brighter') == first and model.calls == calls == 5


def test_with_crops_and_people_coverage_faces_are_found_once(folder, command, model, body_model):
    distant_photo(folder / 'far.png', 'red', seed=6)
    code, document, err = command(folder, '--suggest-brighter', '--suggest-crops',
                                  '--people-coverage')
    assert code == 0 and model.calls == 6 and document['people']['found'] >= 3
    assert set(brighter_in(document)) == {'dark1.png', 'dark2.png'}
    assert 'far.png' in {p['name'] for p in document['photos'] if p['crop']}
    assert err.count('To review them, use the page.') == 1


def test_a_photo_that_cannot_be_measured(folder, command, monkeypatch):
    def fails(path, *how):
        raise ValueError('an odd photo')
    monkeypatch.setattr(faces, 'upright_in_srgb', fails)
    code, document, _ = command(folder, '--suggest-brighter')
    assert code == 0 and brighter_in(document) == {} and 'unreadable' not in document['counts']
    (warning,) = document['warnings']
    assert warning.startswith('3 photos could not be checked for dark faces')


def test_a_photo_that_can_be_searched_for_neither(folder, command, monkeypatch, body_model):
    """Each kind says so, even if it is the same photo."""
    def fails(*how):
        raise ValueError('an odd photo')
    distant_photo(folder / 'far.png', 'yellow', seed=1)
    monkeypatch.setattr(faces, 'upright_in_srgb', fails)
    monkeypatch.setattr(bodies, 'CURRENT', body_entry(fails))
    code, document, _ = command(folder, '--suggest-brighter', '--suggest-crops')
    assert code == 0 and document['counts']['crops suggested'] == 0
    dark, body = document['warnings']
    assert dark.startswith('4 photos could not be checked for dark faces')
    assert body.startswith('1 photo could not be searched for whole bodies')


# ------------------------------------------------------------------------------- refusals

@pytest.fixture
def included(tmp_path, monkeypatch):
    """A copy of the model files that are part of the app, for tests that damage them."""
    folder = shutil.copytree(models.INCLUDED, tmp_path / 'included')
    monkeypatch.setattr(models, 'INCLUDED', folder)
    return folder


def test_without_people_recognition(tmp_path, command):
    """With the real model, in a photo without people."""
    save(tmp_path / 'photos' / 'a.png', scene(1))
    code, _, err = command(tmp_path / 'photos', '--suggest-brighter')
    assert code == 0 and 'With a suggestion for a brighter version: 0.' in err
    assert not models.models_folder().exists()


def test_with_a_damaged_model(tmp_path, command, monkeypatch, included):
    save(tmp_path / 'photos' / 'a.png', scene(1))
    name = faces.FINDER.files[0].name
    (included / name).write_bytes(b'damaged')
    monkeypatch.setattr(measure, '_STEPS', {})                # measuring would fail
    code, document, err = command(tmp_path / 'photos', '--suggest-brighter')
    assert code == 1 and document['outcome'] == 'failed' and not data_folder().exists()
    assert name in err and 'Download Photo Curator again.' in err
    assert 'Suggestions for brighter faces' in err and 'Crop suggestions' not in err


def test_the_model_for_bodies_is_not_needed(tmp_path, command, included):
    save(tmp_path / 'photos' / 'a.png', scene(1))
    (included / bodies.CURRENT.files[0].name).write_bytes(b'damaged')
    assert command(tmp_path / 'photos', '--suggest-brighter')[0] == 0
    code, _, err = command(tmp_path / 'photos', '--suggest-brighter', '--suggest-crops')
    assert code == 1 and 'Crop suggestions' in err and 'brighter faces' not in err
