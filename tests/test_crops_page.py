"""Suggestions and accepted crops on the page, with fake models."""

import io
import json
import shutil
import time
from pathlib import Path

import numpy as np
import pytest
from fake_faces import distant_photo
from helpers import save, scene
from PIL import Image

import photo_curator as app
from curator import bodies, cli, crops, faces, models, paths, store
from curator.export import PROFILES, convert
from curator.folders import list_images
from curator.store import StoreError, open_store
from test_convert import display_p3_profile
from test_people_coverage_page import choose, god_mode as up_to_rank, names, start


@pytest.fixture
def folder(tmp_path, body_model):
    folder = tmp_path / 'photos'
    distant_photo(folder / 'far1.png', 'red', seed=1)
    distant_photo(folder / 'far2.png', 'red', 'green', seed=2)
    distant_photo(folder / 'near.png', 'blue', seed=3, size=(700, 300), start=300)
    save(folder / 'view.png', scene(10, (400, 300)).convert('L'))
    return folder


def god_mode(client, folder, **options):
    """All steps like God Mode runs them. Finish only looks for crops if they are switched on."""
    ranked = up_to_rank(client, folder, **options)
    return start(client, 'finish', folder) if options.get('suggest_crops') else ranked


def photo(answer, name):
    (found,) = [p for p in answer['photos'] if p['name'] == name]
    return found


def marks(answer):
    """{name: whether it is cropped} of the photos with any crop."""
    return {p['name']: p['cropped'] for p in answer['photos'] if 'crops' in p}


def accept(client, folder, name, kind='same', status=200):
    response = client.post('/api/crop', json={'path': str(folder / name), 'kind': kind})
    assert response.status_code == status
    return response.json


def image(client, url):
    response = client.get(url)
    assert response.status_code == 200 and response.mimetype == 'image/jpeg'
    return Image.open(io.BytesIO(response.data))


def restart():
    app.state['rank'].update(scores=[], left_out=[], photos={}, crops={},
                             search=app._no_search())
    store._checked.clear()


# ------------------------------------------------------------------------- the switch

def test_suggestions(folder, client):
    answer = god_mode(client, folder, suggest_crops=True)
    assert answer['progress'] == 100 and answer['crop_suggestions']['complete']
    assert marks(answer) == {'far1.png': False, 'far2.png': False}
    one = photo(answer, 'far1.png')
    assert [c['kind'] for c in one['crops']] == ['same', 'vertical']
    assert not any(c['accepted'] for c in one['crops']) and one['thumb'].startswith('/api/thumb')
    assert 'accepted_thumb' not in one
    assert 'box' not in str(answer) and answer['coverage'] is None


def test_off_by_default(folder, client, model, body_model, monkeypatch):
    monkeypatch.setattr(models, 'load', None)
    answer = god_mode(client, folder)
    assert marks(answer) == {} and answer['crop_suggestions'] is None
    assert model.calls == body_model.calls == 0


def test_the_same_selection_and_text_without_it(folder, client):
    without = god_mode(client, folder, topn=3)
    with_it = god_mode(client, folder, topn=3, suggest_crops=True)
    assert names(with_it) == names(without)
    assert [p['score'] for p in with_it['photos']] == [p['score'] for p in without['photos']]


def test_switching_it_after_rank(folder, client):
    god_mode(client, folder)
    answer = choose(client, suggest_crops=True)
    assert marks(answer) == {} and not answer['crop_suggestions']['complete']
    assert 'Press Start' in answer['not_searched']
    start(client, 'finish', folder)
    assert marks(choose(client, suggest_crops=False)) == {}
    answer = choose(client, suggest_crops=True)
    assert len(marks(answer)) == 2 and answer['crop_suggestions']['complete']


def test_weights_n_and_removed_photos(folder, client, body_model):
    god_mode(client, folder, suggest_crops=True)
    calls = body_model.calls
    for n in (1, 2, 4):
        answer = choose(client, topn=n, weights={'color': 50})
        assert set(marks(answer)) == {'far1.png', 'far2.png'} & set(names(answer))
    answer = client.post('/api/exclude', json={'path': str(folder / 'far1.png')}).json
    assert set(marks(answer)) == {'far2.png'}
    assert len(marks(client.post('/api/restore', json={'all': True}).json)) == 2
    assert body_model.calls == calls


def test_together_with_people_coverage(folder, client, model):
    answer = god_mode(client, folder, suggest_crops=True, people_coverage=True)
    assert answer['coverage']['applied'] and len(marks(answer)) == 2 and model.calls == 4


def test_a_second_rank_decodes_nothing_for_them(folder, client, model, body_model):
    first = god_mode(client, folder, suggest_crops=True)
    calls = model.calls, body_model.calls
    restart()
    start(client, 'rank', folder)
    assert marks(start(client, 'finish', folder)) == marks(first)
    assert (model.calls, body_model.calls) == calls


def test_a_photo_that_cannot_be_searched(folder, client, monkeypatch, model):
    def fails(bgr):
        raise ValueError('an odd photo')
    monkeypatch.setattr(models, 'load', lambda entry: fails if entry is bodies.CURRENT else model)
    answer = god_mode(client, folder, suggest_crops=True)
    assert "couldn't look for crops in 2 photos" in answer['status'] and marks(answer) == {}


def test_stopping(folder, client, monkeypatch, body_model, one_at_a_time):
    def stops(bgr):
        app.state['finish']['cancel'] = True
        return body_model(bgr)
    load = models.load
    monkeypatch.setattr(models, 'load',
                        lambda entry: stops if entry is bodies.CURRENT else load(entry))
    answer = god_mode(client, folder, suggest_crops=True)
    assert answer['status'].startswith('Stopped') and 'looking for crops' in answer['status']
    assert len(answer['photos']) == 4 and not answer['crop_suggestions']['complete']
    monkeypatch.setattr(models, 'load', load)
    done = body_model.calls
    assert len(marks(start(client, 'finish', folder))) == 2 and done == 1 and body_model.calls == 2


# --------------------------------------------------------------- without an installation

def test_nothing_has_to_be_installed(client):
    assert client.get('/api/people/problem').json['problem']
    assert client.get('/api/crops/problems').json == {'problems': []}


def test_the_same_suggestions_without_people_recognition(folder, client, capsys, monkeypatch):
    """In Finish, in God Mode and in `run`."""
    def in_run(*options):
        capsys.readouterr()
        assert cli.main(['run', str(folder), '--suggest-crops', '--json', *options]) == 0
        photos = json.loads(capsys.readouterr().out)['photos']
        return {p['name'] for p in photos if p['crop'] == 'suggested'}

    def suggested(answer):
        return {p['name']: [(c['kind'], c['zoom'], c['image']) for c in p['crops']]
                for p in answer['photos'] if 'crops' in p}
    with_people = suggested(god_mode(client, folder, suggest_crops=True, people_coverage=True))
    assert set(with_people) == in_run('--people-coverage') == {'far1.png', 'far2.png'}
    with open_store() as db:
        db.delete_measurements(''), restart()
    load = models.load

    def without_people(entry):
        if entry is faces.CURRENT:
            raise models.ModelError('it is not installed')
        return load(entry)
    monkeypatch.setattr(models, 'load', without_people)
    assert suggested(god_mode(client, folder, suggest_crops=True,
                              people_coverage=False)) == with_people
    assert in_run() == set(with_people)


# ------------------------------------------------------------------- accepting and undoing

def test_accepting_and_undoing(folder, client):
    before = god_mode(client, folder, suggest_crops=True)
    answer = accept(client, folder, 'far1.png')
    one = photo(answer, 'far1.png')
    assert marks(answer) == {'far1.png': True, 'far2.png': False}
    assert [c['accepted'] for c in one['crops']] == [True, False]
    assert one['accepted_thumb'].startswith('/api/crop')
    assert one['thumb'] == photo(before, 'far1.png')['thumb']
    for step in ('rank', 'finish'):
        assert client.get(f'/api/progress/{step}').json['photos'] == answer['photos']
    one = photo(accept(client, folder, 'far1.png', 'vertical'), 'far1.png')
    assert [c['accepted'] for c in one['crops']] == [False, True]
    assert accept(client, folder, 'far1.png', None)['photos'] == before['photos']


def test_the_page_shows_what_is_exported(folder, client, tmp_path):
    god_mode(client, folder, suggest_crops=True)
    for kind in ('same', 'vertical'):
        one = photo(accept(client, folder, 'far1.png', kind), 'far1.png')
        (shown,) = [c['image'] for c in one['crops'] if c['accepted']]
        (box,) = app.state['rank']['crops'].values()
        expected = Image.open(folder / 'far1.png').convert('RGB').crop(
            crops.pixels(box, 1200, 900))
        for url in (shown, one['accepted_thumb']):
            part = image(client, url)
            assert part.size == expected.size
            assert abs(sum(part.resize((1, 1)).getpixel((0, 0)))
                       - sum(expected.resize((1, 1)).getpixel((0, 0)))) <= 6
        (tmp_path / kind).mkdir()
        client.post('/api/export', json={'profile': 'whatsapp-hd', 'topn': 50,
                                         'output': str(tmp_path / kind)})
        result = wait_for_export(client)
        (file,) = Path(result['folder']).glob('*far1.jpg')
        assert Image.open(file).size == expected.size


def wait_for_export(client):
    for _ in range(2000):
        progress = client.get('/api/progress/export').json
        if not progress['running'] and progress.get('result'):
            return progress['result']
        time.sleep(0.01)
    pytest.fail('the export did not finish')


def test_accepted_crops_after_a_restart_without_the_switch(folder, client, monkeypatch):
    god_mode(client, folder, suggest_crops=True)
    accept(client, folder, 'far1.png')
    restart()
    monkeypatch.setattr(models, 'load', None)                # the models were removed
    answer = start(client, 'rank', folder, suggest_crops=False)
    assert marks(answer) == {'far1.png': True} and answer['crop_suggestions'] is None
    (crop,) = photo(answer, 'far1.png')['crops']
    assert crop['kind'] == 'accepted' and crop['accepted'] and image(client, crop['image'])
    assert marks(accept(client, folder, 'far1.png', None)) == {}


def test_a_crop_that_is_no_longer_suggested(folder, client, monkeypatch):
    god_mode(client, folder, suggest_crops=True)
    accept(client, folder, 'far1.png')
    box = app.state['rank']['crops']['far1.png']
    monkeypatch.setattr(crops, 'ZOOMS', (1.2,))
    start(client, 'rank', folder)
    answer = start(client, 'finish', folder)
    kinds = {c['kind']: c['accepted'] for c in photo(answer, 'far1.png')['crops']}
    assert kinds == {'same': False, 'vertical': False, 'accepted': True}
    assert app.state['rank']['crops']['far1.png'] == box


@pytest.mark.parametrize('kind', ['same', None])
def test_a_crop_that_cannot_be_saved(folder, client, monkeypatch, kind):
    god_mode(client, folder, suggest_crops=True)
    if kind is None:
        accept(client, folder, 'far1.png')
    before = client.get('/api/progress/rank').json['photos']

    def fails(self, photo, box):
        raise StoreError('the disk is full')
    monkeypatch.setattr(store.Store, 'set_crop', fails)
    assert accept(client, folder, 'far1.png', kind, 500) == {'error': 'the disk is full'}
    assert client.get('/api/progress/rank').json['photos'] == before


def test_a_photo_that_was_edited_meanwhile(folder, client):
    answer = god_mode(client, folder, suggest_crops=True)
    url = photo(answer, 'far1.png')['crops'][0]['image']
    save(folder / 'far1.png', scene(7, (1200, 900)))
    assert 'far1.png has changed' in accept(client, folder, 'far1.png', status=500)['error']
    assert client.get(url).status_code == 404


# ------------------------------------------------------------------------------ refusals

@pytest.mark.parametrize('change', [
    {'box': [0, 0, 0.5, 0.5]}, {'kind': [0, 0, 0.5, 0.5]}, {'kind': 'accepted'}, {'kind': 1},
    {'kind': 'closer'}])
def test_the_page_cannot_choose_the_part(folder, client, change):
    god_mode(client, folder, suggest_crops=True)
    response = client.post('/api/crop',
                           json={'path': str(folder / 'far1.png'), 'kind': 'same', **change})
    assert response.status_code == 400 and response.json['error']
    with open_store() as db:
        assert db.crops(folder) == {}


@pytest.mark.parametrize('body', [None, [], 'far1.png', {}, {'path': 'far1.png'}])
def test_a_request_that_makes_no_sense(folder, client, body):
    god_mode(client, folder, suggest_crops=True)
    assert client.post('/api/crop', json=body).status_code == 400


def test_only_ranked_photos(folder, client, tmp_path):
    answer = god_mode(client, folder, suggest_crops=True)
    shutil.copytree(folder, tmp_path / 'other')
    query = photo(answer, 'far1.png')['crops'][0]['image'].split('&', 1)[1]
    paths = [tmp_path / 'other' / 'far1.png', folder / '..' / 'photos' / 'far1.png',
             folder / 'missing.png', 'far1.png', '', folder]
    for path in paths:
        assert client.get(f'/api/crop?path={path}&{query}').status_code == 404
        response = client.post('/api/crop', json={'path': str(path), 'kind': 'same'})
        assert response.status_code == 404 and 'run Rank again' in response.json['error']
    for path in (3, None, ['far1.png']):
        assert client.post('/api/crop', json={'path': path, 'kind': None}).status_code == 404


def test_only_crops_that_exist(folder, client):
    god_mode(client, folder, suggest_crops=True)
    for name, kind in (('near.png', 'same'), ('far1.png', 'accepted'), ('far1.png', 'x')):
        assert client.get(f'/api/crop?path={folder / name}&kind={kind}').status_code == 404
    error = accept(client, folder, 'near.png', 'same', 404)['error']
    assert 'look for crops again' in error


def test_the_cache_keeps_only_what_was_asked_for(folder, client):
    answer = god_mode(client, folder, suggest_crops=True)
    first = photo(answer, 'far1.png')['crops'][0]['image']
    image(client, first)
    assert len(list(paths.cache_folder().glob('*_crop.jpg'))) == 1
    urls = [c['image'] for p in answer['photos'] for c in p.get('crops', [])]
    assert len(set(urls)) == len(urls)


@pytest.mark.parametrize('top', [1, 2, 4])
def test_the_page_and_the_command_line_suggest_the_same(folder, client, capsys, top):
    page = god_mode(client, folder, topn=top, suggest_crops=True)
    if 'far1.png' in marks(page):
        page = accept(client, folder, 'far1.png')
    capsys.readouterr()
    assert cli.main(['run', str(folder), '--top', str(top), '--suggest-crops', '--json']) == 0
    document = json.loads(capsys.readouterr().out)
    chosen = sorted((p for p in document['photos'] if p['rank']), key=lambda p: p['rank'])
    assert names(page) == [p['name'] for p in chosen]
    assert marks(page) == {p['name']: p['crop'] == 'accepted' for p in chosen if p['crop']}


def preview(folder, name, img, **options):
    """How the page shows a photo in the comparison, and how it is exported."""
    img.save(folder / name, **options)
    with open_store() as db:
        listed = {p.name: p for p in db.photos(folder, list_images(folder))}
    file = app.crop_file(listed[name], (0.25, 0.25, 0.5, 0.5))
    exported, _ = convert(folder / name, PROFILES['whatsapp-hd'], (0.25, 0.25, 0.5, 0.5))
    return Image.open(file), exported


def test_the_colours_of_a_preview(folder):
    """The same as of the export, also for wide colours and 16 bits."""
    wide = Image.new('RGB', (400, 300), (230, 120, 20))
    shown, exported = preview(folder, 'wide.jpg', wide, icc_profile=display_p3_profile(),
                              quality=95)
    assert np.abs(np.subtract(shown.getpixel((99, 70)), exported.getpixel((99, 70)))).max() <= 4
    assert abs(shown.getpixel((99, 70))[0] - 230) > 5 and shown.info['icc_profile']
    grey = Image.fromarray(np.linspace(5000, 45000, 120000).reshape(300, 400).astype(np.uint16))
    shown, exported = preview(folder, 'grey.png', grey)
    assert abs(np.mean(shown) - np.mean(exported)) < 2 and np.mean(shown) < 200


def test_no_request_gets_half_of_a_preview(folder, client, monkeypatch):
    url = photo(god_mode(client, folder, suggest_crops=True), 'far1.png')['crops'][0]['image']
    write, other = app.write_preview, []

    def slowly(path, dest, *options):
        dest.write_bytes(b'half')
        if not other:
            other.append(None)
            other[0] = client.get(url).data                     # while the first one is written
        write(path, dest, *options)
    monkeypatch.setattr(app, 'write_preview', slowly)
    first = client.get(url).data
    assert Image.open(io.BytesIO(first)).size == Image.open(io.BytesIO(other[0])).size
    assert not list(paths.cache_folder().glob('*.part'))


def test_the_whole_photo_in_the_comparison(folder, client):
    answer = god_mode(client, folder, suggest_crops=True)
    one = photo(answer, 'far1.png')
    assert image(client, one['whole']).size == (1200, 900)
