"""Including and removing photos on the page: what each step does with a decision, what follows
at once and what needs a Start, and that it is remembered."""

import errno
import json

import pytest
from fake_faces import face_photo
from helpers import blurred, link_to, raw_photo, save, scene
from page_helpers import choose, names, start, up_to_rank

from curator import cli, dates, images, store as saved_data
from curator.store import open_store
from web import session


@pytest.fixture
def folder(tmp_path):
    """A burst of two, of which `burst1.jpg` is the sharper one, three other scenes, a blurry
    photo and a RAW file."""
    folder = tmp_path / 'photos'
    save(folder / 'burst1.jpg', scene(1))
    save(folder / 'burst2.jpg', blurred(scene(1), 0.5))
    for seed, name in ((2, 'two.jpg'), (3, 'three.jpg'), (4, 'four.jpg')):
        save(folder / name, scene(seed))
    save(folder / 'blurry.jpg', blurred(scene(5)))
    raw_photo(folder / 'raw.rw2')
    return folder


def decide(client, path, choice, step=None, status=200):
    """Include or remove a photo like the page does. Returns the answer: the ranking."""
    response = client.post('/api/decision', json={
        'path': str(path), 'choice': choice, **({'step': step} if step else {})})
    assert response.status_code == status, response.json
    return response.json


def shown(client, step):
    return client.get(f'/api/progress/{step}').json


def card(client, step, name):
    (found,) = [p for p in shown(client, step)['photos'] if p['name'] == name]
    return found


def saved(folder):
    with open_store() as store:
        return store.decisions(folder)


def restart(app):
    """The app stops and starts again: only the saved data is left."""
    session.reset_state()
    saved_data._checked.clear()


# ------------------------------------------------------------------- never dropped by the app

def test_an_included_blurry_photo_is_handed_on_and_ranked(folder, client, monkeypatch):
    page = up_to_rank(client, folder, topn=2)
    blurry = card(client, 'cull', 'blurry.jpg')
    assert (blurry['tier'], blurry['kept'], blurry['rejected']) == ('blurry', False, True)
    assert 'blurry.jpg' not in names(page) and not page['included_changed']

    # Nothing is measured for a decision: the ranking says that it is out of date.
    with monkeypatch.context() as patch:
        patch.setattr(images, 'imread_bgr', None)
        answer = decide(client, folder / 'blurry.jpg', 'included')
        assert names(answer) == names(page) and answer['included_changed']
        assert answer['decisions'] == {'included': [str(folder / 'blurry.jpg')], 'removed': []}
        assert not answer['cull_changed']                # one note is enough
        blurry = card(client, 'cull', 'blurry.jpg')
        assert (blurry['tier'], blurry['kept'], blurry['rejected']) == ('blurry', True, False)
        assert shown(client, 'cull')['decisions'] == answer['decisions']
        assert shown(client, 'cull')['stats']['blurry'] == 1
        # Taking it back changes nothing for this ranking, so the note goes.
        assert not decide(client, folder / 'blurry.jpg', None)['included_changed']
        assert not card(client, 'cull', 'blurry.jpg')['kept']
        assert decide(client, folder / 'blurry.jpg', 'included')['included_changed']

    page = up_to_rank(client, folder, topn=2)
    assert 'blurry.jpg' in names(page) and len(names(page)) == 2
    assert not page['included_changed'] and page['included_out'] == []
    assert card(client, 'cull', 'blurry.jpg')['tier'] == 'blurry'
    assert 'blurry.jpg' in names(shown(client, 'dedup'))
    # Now the ranking has it only because it is included.
    assert decide(client, folder / 'blurry.jpg', None)['included_changed']
    assert not decide(client, folder / 'blurry.jpg', 'included')['included_changed']


def test_rank_alone_takes_an_included_blurry_photo(folder, client):
    """The Dedup from before doesn't have it, so Rank builds on Cull."""
    up_to_rank(client, folder, topn=2)
    decide(client, folder / 'blurry.jpg', 'included')
    page = start(client, 'rank', folder, topn=2)
    assert 'blurry.jpg' in names(page) and not page['included_changed']
    assert page['without_dedup'] == 'Cull changed'


def test_a_photo_marked_blurry_by_hand_and_then_included(folder, client):
    up_to_rank(client, folder, topn=2)
    path = str(folder / 'two.jpg')
    assert client.post('/api/toggle-status', json={'path': path, 'tier': 'blurry'}).json['ok']
    assert not card(client, 'cull', 'two.jpg')['kept']
    decide(client, path, 'included')
    marked = card(client, 'cull', 'two.jpg')
    assert (marked['tier'], marked['kept']) == ('blurry', True)
    # A mark of an included photo changes nothing that Cull hands on.
    for tier in ('soft', 'blurry'):
        answer = client.post('/api/toggle-status', json={'path': path, 'tier': tier}).json
        assert answer['kept'] and card(client, 'cull', 'two.jpg')['kept']
    page = up_to_rank(client, folder, topn=2)
    assert 'two.jpg' in names(page) and card(client, 'cull', 'two.jpg')['tier'] == 'blurry'


def test_a_score_that_is_too_low(folder, client, monkeypatch):
    page = up_to_rank(client, folder, topn=4)
    best, last = names(page)[0], names(page)[-1]
    monkeypatch.setattr(images, 'imread_bgr', None)
    top = choose(client, topn=2)
    assert names(top) == names(page)[:2]
    answer = decide(client, folder / last, 'included', 'rank')
    assert names(answer) == [best, last] and [p['rank'] for p in answer['photos']] == [1, 2]
    assert not answer['included_changed'] and answer['only_included'] is None
    assert shown(client, 'finish')['photos'] == answer['photos']


def test_more_included_photos_than_top_n(folder, client):
    page = up_to_rank(client, folder, topn=4)
    choose(client, topn=1)
    for name in names(page)[1:]:
        answer = decide(client, folder / name, 'included')
    assert names(answer) == names(page)[1:] and answer['only_included'] == 3
    assert names(choose(client, topn=3)) == names(page)[1:]
    assert choose(client, topn=3)['only_included'] is None


# -------------------------------------------------------------------------------- groups

def test_an_included_frame_stands_for_its_group(folder, client, monkeypatch):
    page = up_to_rank(client, folder, topn=10)
    assert 'burst1.jpg' in names(page) and 'burst2.jpg' not in names(page)
    before = shown(client, 'dedup')
    assert card(client, 'dedup', 'burst1.jpg')['group'] == 2

    # Dedup shows it at once, without running again, and the groups stay as they are.
    with monkeypatch.context() as patch:
        patch.setattr(images, 'imread_bgr', None)
        answer = decide(client, folder / 'burst2.jpg', 'included')
        assert answer['included_changed'] and names(answer) == names(page)
        after = shown(client, 'dedup')
        assert names(after) == [name.replace('burst1', 'burst2') for name in names(before)]
        assert card(client, 'dedup', 'burst2.jpg')['group'] == 2
        assert after['stats'] == before['stats'] and after['status'] == before['status']
        assert not decide(client, folder / 'burst2.jpg', None)['included_changed']
        assert shown(client, 'dedup')['photos'] == before['photos']
        decide(client, folder / 'burst2.jpg', 'included')

    page = start(client, 'rank', folder, topn=10)
    assert 'burst2.jpg' in names(page) and 'burst1.jpg' not in names(page)
    assert not page['included_changed'] and page['without_dedup'] == ''

    # Two frames of one group both stay.
    assert decide(client, folder / 'burst1.jpg', 'included')['included_changed']
    assert {'burst1.jpg', 'burst2.jpg'} < set(names(shown(client, 'dedup')))
    assert shown(client, 'dedup')['stats'] == before['stats']
    page = start(client, 'rank', folder, topn=10)
    assert {'burst1.jpg', 'burst2.jpg'} < set(names(page)) and not page['included_changed']


def test_dedup_takes_the_included_frame_when_it_runs(folder, client):
    start(client, 'cull', folder)
    decide(client, folder / 'burst2.jpg', 'included')
    kept = names(start(client, 'dedup', folder))
    assert 'burst2.jpg' in kept and 'burst1.jpg' not in kept
    assert card(client, 'dedup', 'burst2.jpg')['group'] == 2


# ------------------------------------------------------------------ the user's filters win

def test_another_file_type(folder, client):
    start(client, 'cull', folder)
    decide(client, folder / 'raw.rw2', 'included')
    page = start(client, 'rank', folder, type='jpg')
    assert 'raw.rw2' not in names(page) and not page['included_changed']
    assert page['included_out'] == [{'name': 'raw.rw2', 'reason': 'another file type'}]
    page = start(client, 'rank', folder, type='all')
    assert 'raw.rw2' in names(page) and page['included_out'] == []


def test_the_other_half_of_a_pair(tmp_path, client):
    save(tmp_path / 'pair.jpg', scene(1))
    raw_photo(tmp_path / 'pair.rw2')
    save(tmp_path / 'other.jpg', scene(2))
    start(client, 'cull', tmp_path)
    decide(client, tmp_path / 'pair.jpg', 'included')
    page = start(client, 'rank', tmp_path, pairs='raw')
    assert names(page) and 'pair.jpg' not in names(page)
    assert page['included_out'] == [
        {'name': 'pair.jpg', 'reason': 'the other half of its RAW+JPG pair is used'}]


def test_outside_the_dates(tmp_path, client):
    save(tmp_path / 'early.jpg', scene(1), taken='2024:06:01 12:00:00')
    save(tmp_path / 'late.jpg', scene(2), taken='2024:06:02 12:00:00')
    start(client, 'cull', tmp_path)
    decide(client, tmp_path / 'early.jpg', 'included')
    page = start(client, 'rank', tmp_path, start='2024-06-02T00:00')    # Cull's dates count
    assert names(page) == ['early.jpg', 'late.jpg'] and page['included_out'] == []
    start(client, 'cull', tmp_path, start='2024-06-02T00:00')
    page = start(client, 'rank', tmp_path)
    assert names(page) == ['late.jpg']
    assert page['included_out'] == [{'name': 'early.jpg', 'reason': 'outside the dates'}]


def test_an_unreadable_photo(folder, client):
    start(client, 'rank', folder)
    decide(client, folder / 'two.jpg', 'included')
    (folder / 'two.jpg').write_bytes(b'not a photo')
    page = start(client, 'rank', folder)
    assert 'two.jpg' not in names(page)
    # Replaced by another file: what the user said about the old one is gone.
    assert page['included_out'] == [] and page['decisions']['included'] == []


def test_a_photo_whose_date_cannot_be_read(tmp_path, client, monkeypatch):
    """It is no longer among the photos of a step that has dates, and is still named."""
    save(tmp_path / 'a.jpg', scene(1), taken='2024:06:02 12:00:00')
    save(tmp_path / 'b.jpg', scene(2), taken='2024:06:02 13:00:00')
    start(client, 'cull', tmp_path)
    decide(client, tmp_path / 'a.jpg', 'included')
    read = dates._read

    def failing(path):
        if path.name == 'a.jpg':
            raise PermissionError(errno.EACCES, 'Permission denied')
        return read(path)
    monkeypatch.setattr(dates, '_read', failing)
    start(client, 'cull', tmp_path, start='2024-06-02T00:00')
    page = start(client, 'rank', tmp_path)
    assert names(page) == ['b.jpg']
    assert page['included_out'] == [{'name': 'a.jpg', 'reason': "couldn't be read"}]


# ------------------------------------------------------- what changed since a step ran

def mark(client, path, tier):
    return client.post('/api/toggle-status', json={'path': str(path), 'tier': tier}).json


@pytest.mark.parametrize('name, tier', [('two.jpg', 'blurry'), ('blurry.jpg', 'sharp')])
def test_a_tier_that_was_set_while_the_photo_was_included(folder, client, name, tier):
    """While it is included, its tier doesn't count. Once it is not, Cull hands on other photos
    than Rank took, and the ranking says so."""
    up_to_rank(client, folder)
    before = name in names(shown(client, 'rank'))
    decide(client, folder / name, 'included')
    assert mark(client, folder / name, tier)['kept']
    answer = decide(client, folder / name, 'included')           # once more changes nothing
    assert not answer['cull_changed']
    answer = decide(client, folder / name, None)
    assert card(client, 'cull', name)['kept'] == (tier == 'sharp')
    assert (name in names(answer)) == before and answer['cull_changed']
    assert not answer['included_changed']
    assert (name in names(up_to_rank(client, folder))) == (tier == 'sharp')


def test_an_inclusion_that_is_taken_back_leaves_the_dedup_as_good_as_it_was(folder, client):
    up_to_rank(client, folder)
    decide(client, folder / 'blurry.jpg', 'included', step='cull')
    assert card(client, 'cull', 'blurry.jpg')['kept']
    assert session._changed_since_dedup(str(folder), session.state['settings']) == 'Cull changed'
    answer = decide(client, folder / 'blurry.jpg', None, step='cull')
    assert not answer['included_changed'] and not answer['cull_changed']
    page = start(client, 'rank', folder)
    assert page['without_dedup'] == '' and 'dedup survivors' in page['status']
    assert 'burst2.jpg' not in names(page) and 'blurry.jpg' not in names(page)


def test_a_mark_that_is_taken_back_leaves_the_dedup_as_good_as_it_was(folder, client):
    up_to_rank(client, folder)
    tier = card(client, 'cull', 'two.jpg')['tier']
    mark(client, folder / 'two.jpg', 'blurry')
    assert start(client, 'rank', folder)['without_dedup'] == 'Cull changed'
    mark(client, folder / 'two.jpg', tier)
    page = start(client, 'rank', folder)
    assert page['without_dedup'] == '' and 'burst2.jpg' not in names(page)


def test_a_dedup_that_runs_while_a_photo_is_included(folder, client):
    """It took its photos before, so Rank doesn't build on it."""
    start(client, 'cull', folder, strictness=1.0)
    start(client, 'dedup', folder, similarity=0.8)
    decide(client, folder / 'blurry.jpg', 'included')
    page = start(client, 'rank', folder)
    assert page['without_dedup'] == 'Cull changed' and 'blurry.jpg' in names(page)
    start(client, 'dedup', folder, similarity=0.8)
    page = start(client, 'rank', folder)
    assert page['without_dedup'] == '' and 'blurry.jpg' in names(page)


def test_a_step_that_starts_while_a_decision_is_saved(folder, client, monkeypatch):
    """Saving can wait for another program. A step that starts meanwhile empties its entry."""
    up_to_rank(client, folder)
    really = session.open_store

    def and_a_start():
        for step in ('cull', 'dedup', 'rank'):
            session.state[step].update(session.NEW_ENTRY[step]())
        return really()
    with monkeypatch.context() as patched:
        patched.setattr(session, 'open_store', and_a_start)
        decide(client, folder / 'two.jpg', 'included')
    assert saved(folder) == {'two.jpg': 'included'}


def test_a_folder_that_a_step_has_under_another_name(folder, tmp_path, client):
    """A decision reaches every step that has the folder, also through a link."""
    link = link_to(tmp_path / 'link', folder)
    start(client, 'cull', folder, strictness=1.0)
    start(client, 'dedup', folder, similarity=0.8)
    page = start(client, 'rank', link)
    assert 'blurry.jpg' not in names(page) and page['without_dedup'] == ''
    answer = decide(client, link / 'blurry.jpg', 'included')
    assert card(client, 'cull', 'blurry.jpg')['kept'] and answer['included_changed']
    assert shown(client, 'cull')['decisions']['included'] == [str(folder / 'blurry.jpg')]
    page = start(client, 'rank', link)
    assert 'blurry.jpg' in names(page) and page['without_dedup'] == 'Cull changed'
    # Removed in Finish under the other name: the gap is in the ranking that has the photo.
    answer = decide(client, folder / 'two.jpg', 'removed', step='finish')
    assert 'two.jpg' not in names(answer) and answer['taken_out'] == 1
    assert len(names(answer)) == len(names(page)) - 1


def test_a_photo_that_no_step_has_under_another_name(folder, tmp_path, client):
    """Only the folders of the steps are looked up, and only for a photo that one of them has
    under the path of the request."""
    other = tmp_path / 'other'
    save(other / 'two.jpg', scene(9))
    up_to_rank(client, folder)
    decide(client, other / 'two.jpg', 'included', status=404)
    assert saved(folder) == {} and saved(other) == {}


# ------------------------------------------------------------------ included and removed

def test_removed_photos_that_are_gone_do_not_count(folder, client):
    up_to_rank(client, folder)
    assert decide(client, folder / 'two.jpg', 'removed')['removed'] == 1
    (folder / 'two.jpg').unlink()
    page = up_to_rank(client, folder)
    assert page['removed'] == 0 and 'two.jpg' not in names(page)


def test_whether_the_user_removed_everything(tmp_path, client):
    save(tmp_path / 'a.jpg', scene(1))
    save(tmp_path / 'b.jpg', scene(2))
    page = start(client, 'rank', tmp_path)
    assert not page['all_removed']
    assert not decide(client, tmp_path / 'a.jpg', 'removed')['all_removed']
    answer = decide(client, tmp_path / 'b.jpg', 'removed')
    assert answer['photos'] == [] and answer['all_removed'] and answer['removed'] == 2
    # Nothing to select for another reason: restoring would bring nothing back.
    decide(client, tmp_path / 'b.jpg', None)
    page = start(client, 'rank', tmp_path, type='raw')
    assert page['photos'] == [] and not page['all_removed'] and page['removed'] == 1

def test_including_and_removing_exclude_each_other(folder, client):
    page = up_to_rank(client, folder, topn=2)
    best, second, third = names(page)[0], names(page)[1], names(choose(client, topn=3))[2]
    choose(client, topn=2)
    answer = decide(client, folder / best, 'included', 'rank')
    assert answer['decisions']['included'] == [str(folder / best)]
    answer = decide(client, folder / best, 'removed', 'rank')
    assert names(answer) == [second, third] and answer['removed'] == 1
    assert answer['decisions'] == {'included': [], 'removed': [str(folder / best)]}
    assert saved(folder) == {best: 'removed'}
    # From Cull, which still shows it.
    answer = decide(client, folder / best, 'included')
    assert names(answer) == [best, second] and answer['removed'] == 0
    assert saved(folder) == {best: 'included'}
    assert decide(client, folder / best, None)['decisions'] == {'included': [], 'removed': []}
    assert saved(folder) == {}


def test_including_a_photo_that_left_a_gap_in_finish(folder, client):
    page = up_to_rank(client, folder, topn=2)
    best, second = names(page)
    answer = decide(client, folder / best, 'removed', 'finish')
    assert names(answer) == [second] and (answer['removed'], answer['taken_out']) == (1, 1)
    answer = decide(client, folder / best, 'included', 'finish')
    assert names(answer) == [best, second] and (answer['removed'], answer['taken_out']) == (0, 0)


def test_restoring_keeps_the_included_photos(folder, client):
    page = up_to_rank(client, folder, topn=3)
    best, second, third = names(page)
    decide(client, folder / third, 'included', 'rank')
    decide(client, folder / best, 'removed', 'rank')
    decide(client, folder / second, 'removed', 'finish')
    answer = client.post('/api/decision', json={'restore': True}).json
    assert names(answer) == [best, second, third]
    assert (answer['removed'], answer['taken_out']) == (0, 0)
    assert saved(folder) == {third: 'included'}


def test_restoring_before_anything_is_ranked(client):
    response = client.post('/api/decision', json={'restore': True})
    assert response.status_code == 400 and response.json == {'error': 'Rank a folder first'}


# ----------------------------------------------------------------------------- remembered

def test_decisions_outlast_a_restart(folder, client, app):
    page = up_to_rank(client, folder, topn=2)
    best = names(page)[0]
    decide(client, folder / 'blurry.jpg', 'included')
    decide(client, folder / best, 'removed', 'finish')
    restart(app)
    assert shown(client, 'rank')['decisions'] == {'included': [], 'removed': []}

    page = start(client, 'cull', folder)
    assert page['decisions'] == {'included': [str(folder / 'blurry.jpg')],
                                 'removed': [str(folder / best)]}
    assert card(client, 'cull', 'blurry.jpg')['kept']
    page = up_to_rank(client, folder, topn=2)
    assert 'blurry.jpg' in names(page) and best not in names(page) and len(names(page)) == 2
    assert (page['removed'], page['taken_out']) == (1, 0)


def test_rank_alone_reads_the_decisions(folder, client, app):
    page = start(client, 'rank', folder, topn=2)
    best = names(page)[0]
    decide(client, folder / best, 'removed', 'rank')
    restart(app)
    page = start(client, 'rank', folder, topn=2)
    assert best not in names(page) and page['removed'] == 1


def test_a_renamed_photo_stays_included(folder, client):
    start(client, 'cull', folder)
    decide(client, folder / 'blurry.jpg', 'included')
    (folder / 'blurry.jpg').rename(folder / 'renamed.jpg')
    page = up_to_rank(client, folder, topn=2)
    assert 'renamed.jpg' in names(page)
    assert page['decisions']['included'] == [str(folder / 'renamed.jpg')]


# -------------------------------------------------------------------------------- people

def test_including_from_a_face(tmp_path, client, model):
    folder = tmp_path / 'photos'
    face_photo(folder / '1.png', 'red')
    face_photo(folder / '2.png', 'red', seed=2)
    start(client, 'people', folder)
    (person,) = client.get('/api/people').json['people']
    path = person[0]['path']
    decide(client, path, 'included')
    assert client.get('/api/people').json['decisions'] == {'included': [path], 'removed': []}
    assert saved(folder) == {person[0]['name']: 'included'}


def test_faces_of_the_best_photos_come_first(tmp_path, client, model):
    folder = tmp_path / 'photos'
    for seed in (1, 2, 3):
        face_photo(folder / f'{seed}.png', 'red', seed=seed)
    start(client, 'people', folder)

    def faces():
        (person,) = client.get('/api/people').json['people']
        return [face['name'] for face in person]
    assert faces() == ['1.png', '2.png', '3.png']             # not ranked: by name
    page = start(client, 'rank', folder)
    assert faces() == names(page) != ['1.png', '2.png', '3.png']
    # It follows the weights, as the ranking does.
    for weight in ('color', 'sharpness', 'composition'):
        page = choose(client, weights={**dict.fromkeys(page['photos'][0]['scores'], 0),
                                       weight: 50})
        assert faces() == names(page)


# ------------------------------------------------------------------------- what is refused

def test_a_photo_that_no_step_has(folder, tmp_path, client):
    decide(client, folder / 'two.jpg', 'included', status=404)
    start(client, 'cull', folder)
    other = save(tmp_path / 'other' / 'two.jpg', scene(9))
    for path in (other, folder / 'missing.jpg', folder / '..' / 'photos' / 'two.jpg', ''):
        answer = decide(client, path, 'included', status=404)
        assert 'no longer has this photo' in answer['error']
    assert saved(folder) == {} and saved(other.parent) == {}
    decide(client, folder / 'two.jpg', 'included')
    assert saved(folder) == {'two.jpg': 'included'}


@pytest.mark.parametrize('body', [
    {'path': 'PATH', 'choice': 'kept'}, {'path': 'PATH', 'choice': ['included']},
    {'path': 5, 'choice': 'included'}, {'path': 'PATH'}, {'choice': 'included'},
    {'path': 'PATH', 'choice': 'included', 'step': 'nope'},
    {'path': 'PATH', 'choice': 'included', 'all': True}, {'restore': False}, {}])
def test_a_wrong_request(folder, client, body):
    start(client, 'cull', folder)
    body = {key: str(folder / 'two.jpg') if value == 'PATH' else value
            for key, value in body.items()}
    response = client.post('/api/decision', json=body)
    assert response.status_code == 400 and 'Say which photo' in response.json['error']
    assert saved(folder) == {}
    assert client.post('/api/decision', json=['included']).status_code == 400


def test_the_old_routes_are_gone(client):
    for route in ('/api/exclude', '/api/restore'):
        assert client.post(route, json={'all': True}).status_code == 404


# ----------------------------------------------------------------- the page and the command line

@pytest.fixture
def with_people(tmp_path):
    """The burst, scenes, a blurry photo, and people: red in three photos, green in one of
    them, and yellow in one. All without colours, in which the model would see faces."""
    folder = tmp_path / 'photos'
    save(folder / 'burst1.png', scene(1).convert('L'))
    save(folder / 'burst2.png', blurred(scene(1).convert('L'), 0.5))
    for seed in range(4):
        face_photo(folder / f'view{seed}.png', seed=10 + seed)
    face_photo(folder / 'red1.png', 'red', seed=1)
    face_photo(folder / 'red2.png', 'red', 'green', seed=2)
    face_photo(folder / 'red3.png', 'red', seed=3)
    face_photo(folder / 'yellow.png', 'yellow', seed=4)
    save(folder / 'blurry.png', blurred(scene(5).convert('L')))
    return folder


@pytest.mark.parametrize('coverage', [False, True])
@pytest.mark.parametrize('top', [2, 4, 50])
def test_the_page_and_the_command_line_select_the_same(with_people, client, model, capsys, top,
                                                       coverage):
    folder = with_people
    removed = names(up_to_rank(client, folder, topn=top, people_coverage=coverage))[0]
    for name in ('blurry.png', 'burst2.png'):
        decide(client, folder / name, 'included')
    decide(client, folder / removed, 'removed', 'rank')
    page = up_to_rank(client, folder, topn=top, people_coverage=coverage)
    assert not page['included_changed'] and page['removed'] == 1

    capsys.readouterr()
    options = ['--people-coverage'] if coverage else []
    assert cli.main(['run', str(folder), '--top', str(top), '--json', *options]) == 0
    document = json.loads(capsys.readouterr().out)
    chosen = sorted((p for p in document['photos'] if p['rank']), key=lambda p: p['rank'])
    assert names(page) == [p['name'] for p in chosen]
    assert {'blurry.png', 'burst2.png'} <= set(names(page))
    assert not {'burst1.png', removed}.intersection(names(page))
    assert len(names(page)) == min(top, 11 - len({'burst1.png', removed}))
    assert {p['name']: p['decided'] for p in document['photos'] if p['decided']} == {
        'blurry.png': 'included', 'burst2.png': 'included', removed: 'removed'}
