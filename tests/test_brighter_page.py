"""Suggested and accepted brighter versions on the page, with fake models."""

import json
import shutil
from pathlib import Path

import numpy as np
import page_helpers
import pytest
from fake_faces import body_entry, dark_photo, face_photo
from helpers import scene, save
from page_helpers import (accept_crop, brighter_marks as marks, choose, crop_marks, image, names,
                          photo, restart, start, up_to_rank, wait_for_export)
from PIL import Image

from curator import bodies, brighter, cli, faces, models, store
from curator.store import StoreError, open_store
from web import app


@pytest.fixture
def folder(tmp_path, body_model):
    """One photo with a suggestion of each kind, one with both, and one without any."""
    folder = tmp_path / 'photos'
    dark_photo(folder / 'both.png', 'shadow', seed=1, size=(1200, 900), start=500)
    dark_photo(folder / 'dark.png', 'dusk', seed=2, size=(700, 300), start=300)
    dark_photo(folder / 'far.png', 'yellow', seed=3, size=(1200, 900), start=500)
    face_photo(folder / 'view.png', seed=10)
    return folder


def god_mode(client, folder, **options):
    """With brighter versions, unless a test switches them off."""
    return page_helpers.god_mode(client, folder, **{'suggest_brighter': True, **options})


def accept(client, folder, name, kind='full', status=200):
    response = client.post('/api/brighter', json={'path': str(folder / name), 'kind': kind})
    assert response.status_code == status
    return response.json


def version(one, kind='full'):
    """The address of a brighter version of one photo of an answer."""
    (url,) = [v['image'] for v in one['brighter']['versions'] if v['kind'] == kind]
    return url


def used(answer, name='dark.png'):
    """The versions of a photo, and which of them is accepted."""
    those = photo(answer, name)['brighter']['versions']
    return [v['kind'] for v in those], [v['kind'] for v in those if v['accepted']]


def brightness(img):
    return np.asarray(img, np.float32).mean()


BOTH = {'both.png': False, 'dark.png': False}


# ------------------------------------------------------------------------- the switch

def test_suggestions(folder, client, body_model):
    answer = god_mode(client, folder)
    assert answer['progress'] == 100 and answer['brighter_suggestions'] == {'complete': True}
    assert 'looked for brighter versions in 4 photos' in answer['status']
    assert marks(answer) == BOTH and crop_marks(answer) == {} and body_model.calls == 0
    assert answer['crop_suggestions'] is None and not answer['not_searched']
    one = photo(answer, 'dark.png')
    assert set(one['brighter']) == {'accepted', 'kept', 'before', 'versions'}
    assert used(answer) == (['little', 'full'], []) and not one['brighter']['kept']
    assert 'accepted_thumb' not in one
    assert not any(word in json.dumps(answer) for word in ('stops', 'lightness', 'rest'))


def test_off_by_default(folder, client, model, monkeypatch):
    monkeypatch.setattr(models, 'load', None)
    answer = god_mode(client, folder, suggest_brighter=False)
    assert marks(answer) == {} and answer['brighter_suggestions'] is None and model.calls == 0
    with open_store() as db:
        assert db._query("SELECT * FROM measurement WHERE step LIKE 'faces%'") == []


def test_the_same_selection_and_text_without_it(folder, client):
    without = god_mode(client, folder, topn=3, suggest_brighter=False)
    with_it = god_mode(client, folder, topn=3)
    assert [(p['name'], p['score']) for p in with_it['photos']] == [
        (p['name'], p['score']) for p in without['photos']]


def test_both_kinds_at_once(folder, client, model, body_model):
    answer = god_mode(client, folder, suggest_crops=True, people_coverage=True)
    assert 'looked for brighter versions and crops in 4 photos' in answer['status']
    assert marks(answer) == BOTH and set(crop_marks(answer)) == {'both.png', 'far.png'}
    assert model.calls == 4


def test_switching_the_second_one_on_later(folder, client, model):
    god_mode(client, folder)
    answer = choose(client, suggest_crops=True)
    assert marks(answer) == BOTH and 'for crops in all of these photos yet' in answer['not_searched']
    answer = choose(client, suggest_brighter=False)
    assert marks(answer) == {} and answer['brighter_suggestions'] is None
    answer = start(client, 'finish', folder)
    assert set(crop_marks(answer)) == {'both.png', 'far.png'} and marks(answer) == {}
    answer = choose(client, suggest_brighter=True)
    assert marks(answer) == BOTH and not answer['not_searched'] and model.calls == 4


def test_what_was_not_searched_yet(folder, client):
    up_to_rank(client, folder)
    answer = choose(client, suggest_brighter=True)
    assert marks(answer) == {} and not answer['brighter_suggestions']['complete']
    assert ('for brighter versions in all of these photos yet. Press Start'
            in answer['not_searched'])
    answer = choose(client, suggest_crops=True)
    assert 'for crops and brighter versions in all of these' in answer['not_searched']


def test_weights_n_and_removed_photos(folder, client):
    god_mode(client, folder)
    for n in (1, 2, 4):
        answer = choose(client, topn=n, weights={'color': 50})
        assert set(marks(answer)) == set(BOTH) & set(names(answer))
    answer = client.post('/api/decision', json={'path': str(folder / 'dark.png'), 'choice': 'removed'}).json
    assert set(marks(answer)) == {'both.png'}
    assert marks(client.post('/api/decision', json={'restore': True}).json) == BOTH


@pytest.mark.parametrize('broken', ['lightness', 'bodies'])
def test_one_kind_goes_on_if_the_other_fails(folder, client, monkeypatch, broken):
    def fails(*how):
        raise ValueError('an odd photo')
    if broken == 'lightness':
        monkeypatch.setattr(faces, 'upright_in_srgb', fails)
    else:
        load = models.load
        monkeypatch.setattr(models, 'load',
                            lambda entry: fails if entry is bodies.CURRENT else load(entry))
    answer = god_mode(client, folder, suggest_crops=True)
    assert marks(answer) == ({} if broken == 'lightness' else BOTH)
    assert bool(crop_marks(answer)) == (broken == 'lightness')
    what = 'brighter versions in 3' if broken == 'lightness' else 'crops in 2'
    assert f"couldn't look for {what} photos" in answer['status']
    assert answer['status'].count("couldn't look for") == 1


def test_stopping(folder, client, monkeypatch, one_at_a_time):
    read = faces.upright_in_srgb

    def stops(path, *how):
        app.state['finish']['cancel'] = True
        return read(path, *how)
    monkeypatch.setattr(faces, 'upright_in_srgb', stops)
    answer = god_mode(client, folder)
    assert answer['status'].startswith('Stopped')
    assert 'looking for brighter versions' in answer['status']
    assert len(answer['photos']) == 4 and not answer['brighter_suggestions']['complete']
    monkeypatch.setattr(faces, 'upright_in_srgb', read)
    assert marks(start(client, 'finish', folder)) == BOTH


def test_stopping_while_looking_for_the_second_kind(folder, client, monkeypatch, body_model,
                                                    one_at_a_time):
    """The search for the first kind stays complete, with what it found."""
    def stops(bgr):
        app.state['finish']['cancel'] = True
        return body_model(bgr)
    monkeypatch.setattr(bodies, 'CURRENT', body_entry(stops))
    answer = god_mode(client, folder, suggest_crops=True)
    assert answer['status'].startswith('Stopped') and 'looking for crops' in answer['status']
    assert answer['brighter_suggestions']['complete'] and marks(answer) == BOTH
    assert not answer['crop_suggestions']['complete']


def test_a_damaged_model(folder, client, monkeypatch, tmp_path):
    up_to_rank(client, folder)
    monkeypatch.undo()                       # the real models, in a copy
    monkeypatch.setenv('PHOTOCURATOR_DATA', str(tmp_path / 'data'))
    included = shutil.copytree(models.INCLUDED, tmp_path / 'included')
    monkeypatch.setattr(models, 'INCLUDED', included)
    assert client.get('/api/brighter/problems').json == {'problems': []}
    (included / bodies.CURRENT.files[0].name).write_bytes(b'damaged')
    assert client.get('/api/brighter/problems').json == {'problems': []}
    assert len(client.get('/api/crops/problems').json['problems']) == 1
    (included / faces.FINDER.files[0].name).write_bytes(b'damaged')
    (problem,) = client.get('/api/brighter/problems').json['problems']
    assert faces.FINDER.files[0].name in problem and 'Download Photo Curator again.' in problem


def test_only_the_models_that_are_needed(folder, client, monkeypatch):
    up_to_rank(client, folder)
    load = models.load

    def without_bodies(entry):
        if entry is bodies.CURRENT:
            raise models.ModelError('it is damaged')
        return load(entry)
    monkeypatch.setattr(models, 'load', without_bodies)
    assert marks(start(client, 'finish', folder, suggest_brighter=True)) == BOTH
    response = client.post('/api/run/finish', json={
        'folder': str(folder), 'suggest_brighter': True, 'suggest_crops': True})
    assert response.status_code == 400


def test_the_same_suggestions_without_people_recognition(folder, client, monkeypatch):
    def numbers():
        return dict(app.state['rank']['search']['brighter'])
    god_mode(client, folder, people_coverage=True)
    with_people = numbers()
    with open_store() as db:
        db.delete_measurements(''), restart()
    load = models.load

    def without_people(entry):
        if entry is faces.CURRENT:
            raise models.ModelError('it is not installed')
        return load(entry)
    monkeypatch.setattr(models, 'load', without_people)
    god_mode(client, folder, people_coverage=False)
    assert numbers() == with_people and set(with_people) == set(BOTH)


@pytest.mark.parametrize('top', [1, 2, 4])
def test_the_page_and_the_command_line_suggest_the_same(folder, client, capsys, top):
    page = god_mode(client, folder, topn=top)
    if 'dark.png' in marks(page):
        page = accept(client, folder, 'dark.png')
    if 'both.png' in marks(page):
        page = accept(client, folder, 'both.png', None)
    capsys.readouterr()
    assert cli.main(['run', str(folder), '--top', str(top), '--suggest-brighter', '--json']) == 0
    document = json.loads(capsys.readouterr().out)
    chosen = sorted((p for p in document['photos'] if p['rank']), key=lambda p: p['rank'])
    assert names(page) == [p['name'] for p in chosen]
    marked = {name: accepted for name, accepted in marks(page).items() if name not in kept(page)}
    assert marked == {p['name']: p['brighter'] == 'accepted' for p in chosen if p['brighter']}


# ------------------------------------------------------------------- accepting and undoing

def test_accepting_and_undoing(folder, client):
    before = god_mode(client, folder)
    answer = accept(client, folder, 'dark.png')
    one = photo(answer, 'dark.png')
    assert marks(answer) == {'both.png': False, 'dark.png': True}
    assert one['accepted_thumb'].startswith('/api/crop')
    assert one['thumb'] == photo(before, 'dark.png')['thumb']
    for step in ('rank', 'finish'):
        assert client.get(f'/api/progress/{step}').json['photos'] == answer['photos']
    assert used(answer) == (['little', 'full'], ['full'])
    answer = accept(client, folder, 'dark.png', 'little')
    assert used(answer) == (['little', 'full'], ['little'])
    answer = accept(client, folder, 'dark.png', None)
    assert used(answer) == (['little', 'full'], []) and marks(answer) == BOTH
    kept = photo(answer, 'dark.png')
    assert kept['brighter'].pop('kept') and 'accepted_thumb' not in kept
    kept['brighter']['kept'] = False
    assert answer['photos'] == before['photos']                  # nothing else has changed


def test_the_pictures(folder, client):
    one = photo(god_mode(client, folder), 'dark.png')
    before, little, full = (image(client, url) for url in (
        one['brighter']['before'], version(one, 'little'), version(one)))
    assert before.size == little.size == full.size == (700, 300)
    assert brightness(full) > brightness(little) + 0.5 > brightness(before) + 1
    assert abs(brightness(before) - brightness(Image.open(folder / 'dark.png'))) < 1


@pytest.mark.parametrize('kind', ['little', 'full'])
def test_the_page_shows_what_is_exported(folder, client, tmp_path, kind):
    god_mode(client, folder, suggest_crops=True)
    accept_crop(client, folder, 'both.png')
    answer = accept(client, folder, 'both.png', kind)
    accept(client, folder, 'dark.png')
    one = photo(answer, 'both.png')
    (tmp_path / 'out').mkdir()
    client.post('/api/export', json={'profile': 'whatsapp-hd', 'topn': 50,
                                     'output': str(tmp_path / 'out')})
    result = wait_for_export(client)
    assert result['notes'] == []
    (file,) = Path(result['folder']).glob('*both.jpg')
    exported = Image.open(file)
    (chosen,) = [c['image'] for c in one['crops'] if c['accepted']]
    for url in (one['accepted_thumb'], version(one, kind), chosen):
        shown = image(client, url)
        assert shown.size == exported.size
        assert np.abs(np.asarray(shown.resize((16, 12)), np.int16)
                      - np.asarray(exported.resize((16, 12)), np.int16)).max() <= 5
    assert brightness(image(client, one['brighter']['before'])) < brightness(exported) - 1


def test_large_enough_to_fill_a_window(folder, client):
    dark_photo(folder / 'large.png', 'shadow', seed=4, size=(3000, 2000), start=500)
    one = photo(god_mode(client, folder), 'large.png')
    assert image(client, version(one)).size == (2048, 1365)
    assert image(client, one['brighter']['before']).size == (2048, 1365)


def test_a_crop_does_not_change_how_bright_it_is(folder, client):
    god_mode(client, folder, suggest_crops=True)
    how = app.state['rank']['search']['brighter']['both.png']
    accept(client, folder, 'both.png')
    assert app.state['rank']['brighter']['both.png'] == how
    answer = accept_crop(client, folder, 'both.png')
    assert marks(answer)['both.png'] and crop_marks(answer)['both.png']
    assert app.state['rank']['brighter']['both.png'] == how
    answer = accept_crop(client, folder, 'both.png', None)
    assert marks(answer)['both.png'] and not crop_marks(answer)['both.png']
    assert image(client, photo(answer, 'both.png')['accepted_thumb']).size == (1200, 900)
    accept_crop(client, folder, 'both.png')
    answer = accept(client, folder, 'both.png', None)
    assert not marks(answer)['both.png'] and crop_marks(answer)['both.png']


def test_every_change_has_another_address(folder, client):
    """Browsers keep the pictures, so another picture needs another address."""
    seen = {}

    def look(answer):
        one = photo(answer, 'both.png')
        urls = [c['image'] for c in one['crops']] + [one['whole'], one['brighter']['before'],
                                                     version(one, 'little'), version(one)]
        for url in urls + ([one['accepted_thumb']] if 'accepted_thumb' in one else []):
            data = client.get(url).data
            assert seen.setdefault(url, data) == data
    look(god_mode(client, folder, suggest_crops=True))
    look(accept(client, folder, 'both.png'))
    look(accept_crop(client, folder, 'both.png'))
    look(accept_crop(client, folder, 'both.png', 'vertical'))
    look(accept(client, folder, 'both.png', 'little'))
    look(accept(client, folder, 'both.png', None))


def test_an_old_address_is_not_kept(folder, client):
    """It shows what is accepted now, so the browser must not keep it as something else."""
    one = photo(god_mode(client, folder, suggest_crops=True), 'both.png')
    url = one['crops'][0]['image']
    assert 'max-age' in client.get(url).headers['Cache-Control']
    accept(client, folder, 'both.png')
    assert client.get(url).headers['Cache-Control'] == 'no-store'


def test_after_a_restart_without_the_switch(folder, client, monkeypatch):
    god_mode(client, folder)
    accept(client, folder, 'dark.png')
    restart()
    monkeypatch.setattr(models, 'load', None)
    answer = start(client, 'rank', folder, suggest_brighter=False)
    assert marks(answer) == {'dark.png': True} and answer['brighter_suggestions'] is None
    one = photo(answer, 'dark.png')
    assert used(answer) == (['accepted'], ['accepted'])
    after, before = version(one, 'accepted'), one['brighter']['before']
    assert brightness(image(client, after)) > brightness(image(client, before)) + 1
    assert marks(accept(client, folder, 'dark.png', None)) == {}
    for kind in ('full', 'little', None):
        assert 'look for brighter versions again' in accept(client, folder, 'dark.png', kind,
                                                            404)['error']


def test_other_rules_do_not_change_an_accepted_one(folder, client, monkeypatch):
    god_mode(client, folder)
    before = photo(accept(client, folder, 'dark.png'), 'dark.png')
    picture = client.get(version(before)).data
    monkeypatch.setattr(brighter, '_MOST', 0.2)
    answer = god_mode(client, folder)
    one = photo(answer, 'dark.png')
    assert used(answer) == (['little', 'full', 'accepted'], ['accepted'])
    assert client.get(version(one, 'accepted')).data == picture
    assert one['accepted_thumb'] == before['accepted_thumb']
    answer = accept(client, folder, 'dark.png')
    assert used(answer) == (['little', 'full'], ['full'])


def test_deleting_the_face_data(folder, client):
    god_mode(client, folder)
    accept(client, folder, 'dark.png')
    assert client.post('/api/people/delete').status_code == 200
    answer = client.get('/api/progress/finish').json
    assert marks(answer) == {'dark.png': True} and not answer['brighter_suggestions']['complete']
    restart()
    assert marks(start(client, 'rank', folder)) == {'dark.png': True}


@pytest.mark.parametrize('kind', ['little', 'full', None])
def test_a_choice_that_cannot_be_saved(folder, client, monkeypatch, kind):
    god_mode(client, folder)
    if not kind:
        accept(client, folder, 'dark.png')
    before = client.get('/api/progress/rank').json['photos']

    def fails(self, photo, how):
        raise StoreError('the disk is full')
    monkeypatch.setattr(store.Store, 'set_brighter', fails)
    assert accept(client, folder, 'dark.png', kind, 500) == {'error': 'the disk is full'}
    assert client.get('/api/progress/rank').json['photos'] == before


def test_a_photo_that_was_edited_meanwhile(folder, client):
    one = photo(god_mode(client, folder), 'dark.png')
    save(folder / 'dark.png', scene(7, (700, 300)))
    assert 'dark.png has changed' in accept(client, folder, 'dark.png', status=500)['error']
    for url in (version(one), version(one, 'little'), one['brighter']['before']):
        assert client.get(url).status_code == 404


# ----------------------------------------------------------------------- kept as it is

def kept(answer):
    return {p['name'] for p in answer['photos'] if 'brighter' in p and p['brighter']['kept']}


def test_keeping_a_photo_as_it_is(folder, client, monkeypatch):
    answer = god_mode(client, folder)
    assert kept(answer) == set()
    answer = accept(client, folder, 'dark.png', None)
    assert kept(answer) == {'dark.png'} and marks(answer) == BOTH
    assert client.get('/api/progress/finish').json['photos'] == answer['photos']
    restart()
    assert kept(god_mode(client, folder)) == {'dark.png'}         # not suggested again
    answer = accept(client, folder, 'dark.png', 'little')         # another choice
    assert kept(answer) == set() and used(answer)[1] == ['little']
    answer = accept(client, folder, 'dark.png', None)
    assert kept(answer) == {'dark.png'} and used(answer)[1] == []


def test_a_kept_photo_is_exported_as_it_is(folder, client, tmp_path):
    god_mode(client, folder)
    accept(client, folder, 'dark.png')
    accept(client, folder, 'dark.png', None)
    (tmp_path / 'out').mkdir()
    client.post('/api/export', json={'profile': 'whatsapp-hd', 'topn': 50,
                                     'output': str(tmp_path / 'out')})
    (file,) = Path(wait_for_export(client)['folder']).glob('*dark.jpg')
    assert abs(brightness(Image.open(file)) - brightness(Image.open(folder / 'dark.png'))) < 1


def test_without_the_switch_a_kept_photo_has_nothing(folder, client):
    god_mode(client, folder)
    accept(client, folder, 'dark.png', None)
    assert marks(choose(client, suggest_brighter=False)) == {}


def test_an_edited_photo_can_have_a_suggestion_again(folder, client):
    god_mode(client, folder)
    accept(client, folder, 'dark.png', None)
    dark_photo(folder / 'dark.png', 'dusk', seed=20, size=(700, 300), start=300)
    answer = god_mode(client, folder)
    assert kept(answer) == set() and marks(answer) == BOTH


# ------------------------------------------------------------------------------ refusals

@pytest.mark.parametrize('change', [
    {'stops': 3}, {'dark': -9, 'light': 0}, {'kind': 0.5}, {'kind': 1}, {'kind': True},
    {'kind': {'stops': 1}}, {'kind': 'accepted'}, {'kind': 'before'}])
def test_the_page_cannot_choose_how_much(folder, client, change):
    god_mode(client, folder)
    response = client.post('/api/brighter',
                           json={'path': str(folder / 'dark.png'), 'kind': 'full', **change})
    assert response.status_code == 400 and response.json['error']
    with open_store() as db:
        assert db.brighter(folder) == {}


@pytest.mark.parametrize('body', [None, [], 'dark.png', {}, {'path': 'dark.png'}, {'kind': 'full'}])
def test_a_request_that_makes_no_sense(folder, client, body):
    god_mode(client, folder)
    assert client.post('/api/brighter', json=body).status_code == 400


def test_only_ranked_photos(folder, client, tmp_path):
    god_mode(client, folder)
    shutil.copytree(folder, tmp_path / 'other')
    for path in (tmp_path / 'other' / 'dark.png', folder / '..' / 'photos' / 'dark.png',
                 folder / 'missing.png', 'dark.png', '', folder):
        assert client.get(f'/api/brighter?path={path}&kind=full').status_code == 404
        response = client.post('/api/brighter', json={'path': str(path), 'kind': 'full'})
        assert response.status_code == 404 and 'run Rank again' in response.json['error']
    for path in (3, None, ['dark.png']):
        assert client.post('/api/brighter', json={'path': path, 'kind': 'full'}).status_code == 404


def test_only_versions_that_exist(folder, client):
    god_mode(client, folder)
    for name, kind in (('view.png', 'full'), ('far.png', 'before'), ('dark.png', 'x'),
                       ('dark.png', ''), ('dark.png', 'accepted')):
        assert client.get(f'/api/brighter?path={folder / name}&kind={kind}').status_code == 404
    for kind in ('little', 'full', None):
        assert 'look for brighter versions again' in accept(client, folder, 'view.png', kind,
                                                            404)['error']


def test_another_site_cannot_accept_one(folder, client):
    god_mode(client, folder)
    response = client.post('/api/brighter', json={'path': str(folder / 'dark.png'), 'kind': 'full'},
                           headers={'Origin': 'http://example.com'})
    assert response.status_code == 403
