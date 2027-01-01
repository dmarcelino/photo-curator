"""Whether a step uses the results of the steps before it, if they were made with something
else than what it gets: other settings, or another name of the folder."""

import os
from dataclasses import fields, replace

import pytest
from helpers import blurred, link_to, raw_photo, save, scene, selected
from page_helpers import choose, names, start, wait_until_done
from step_helpers import STEPS, prepare

from curator import images, pipeline


@pytest.fixture
def raw_and_jpg(tmp_path):
    """One shot as a RAW file and as a JPG, of which Dedup keeps the JPG."""
    folder = tmp_path / 'photos'
    raw = raw_photo(folder / 'shot.rw2')
    save(folder / 'shot.jpg', images.open_image_pil(raw).convert('RGB'))
    return folder


def mark(client, path, tier):
    answer = client.post('/api/toggle-status', json={'path': str(path), 'tier': tier})
    assert answer.json['ok']


@pytest.mark.parametrize('asked, options', [
    ({'type': 'raw'}, ('--type', 'raw')),
    ({'pairs': 'raw'}, ('--pairs', 'raw')),
], ids=['file type', 'pairs'])
def test_rank_with_another_setting_than_dedup(raw_and_jpg, client, command, asked, options):
    start(client, 'cull', raw_and_jpg)
    assert names(start(client, 'dedup', raw_and_jpg)) == ['shot.jpg']
    ranked = start(client, 'rank', raw_and_jpg, **asked)
    code, document, _ = command(raw_and_jpg, *options)
    assert code == 0 and selected(document) == ['shot.rw2']
    # It uses what Cull kept, as after a changed mark. In this folder, that gives the same as
    # the command line, which looks for similar photos again.
    assert names(ranked) == ['shot.rw2']
    assert 'dedup again' in ranked['status'].lower()


# Another valid value for each setting than its default, as a request has it.
OTHERS = {'strictness': 0.7, 'adaptive': False, 'rescue': False, 'similarity': 0.9, 'type': 'raw',
          'pairs': 'raw', 'weights': {'color': 50}, 'top': 3, 'profile': 'x',
          'original_names': True,
          'people_coverage': True, 'alike': 0.31, 'suggest_crops': True, 'suggest_brighter': True,
          'start': '2024-06-01T12:00', 'end': '2024-06-01T14:00'}
AGAIN = ' changed since Dedup, run Dedup again to leave out duplicates'


@pytest.fixture
def deduped(raw_and_jpg, client):
    """That shot and two other photos, after Cull and Dedup with the defaults."""
    save(raw_and_jpg / 'one.jpg', scene(1))
    save(raw_and_jpg / 'two.jpg', scene(2))
    start(client, 'cull', raw_and_jpg)
    assert sorted(names(start(client, 'dedup', raw_and_jpg))) == ['one.jpg', 'shot.jpg', 'two.jpg']
    return raw_and_jpg


@pytest.mark.parametrize('name', [field.name for field in fields(pipeline.Settings)])
def test_which_setting_makes_a_dedup_outdated(deduped, client, model, name):
    """Each on its own. A new setting needs a value here, and a line in the table."""
    outdated = 'dedup' in pipeline.MAKES_OUTDATED[name]
    if name in ('profile', 'original_names'):      # only the request for an export names them
        held = pipeline.defaults()
        assert outdated == bool(pipeline.outdated_by(
            'dedup', held, replace(held, **{name: OTHERS[name]})))
        return
    if name == 'alike':
        low, high = pipeline.limits_of(name)
        assert low <= OTHERS[name] <= high and OTHERS[name] != pipeline.defaults().alike
    setting = pipeline.SETTINGS.get(name)    # None for the dates
    status = start(client, 'rank', deduped,
                   **{setting.in_request if setting else name: OTHERS[name]})['status']
    assert status.startswith('Done · ranked ')
    assert ('dedup survivors' in status) == (not outdated)
    assert ('run Dedup again' in status) == outdated


@pytest.mark.parametrize('asked, chain, ranked', [
    ({'type': 'raw'}, f'ranked 1 sharp photos · The file type{AGAIN} · RAW only (1 of 4)',
     ['shot.rw2']),
    ({'pairs': 'raw'}, f'ranked 3 sharp photos · RAW+JPG pairs{AGAIN} · 1 RAW+JPG pairs → RAW',
     ['one.jpg', 'shot.rw2', 'two.jpg']),
    ({'type': 'raw', 'pairs': 'raw'}, f'ranked 1 sharp photos · The file type and RAW+JPG pairs'
     f'{AGAIN} · RAW only (1 of 4)', ['shot.rw2']),
], ids=['file type', 'pairs', 'both'])
def test_rank_says_what_changed_since_dedup(deduped, client, asked, chain, ranked):
    progress = start(client, 'rank', deduped, **asked)
    assert progress['status'].startswith(f'Done · {chain} · elapsed ')
    assert sorted(names(progress)) == ranked


def test_the_ranking_says_that_it_has_no_dedup(deduped, client, model):
    """Not only the status of Rank, which Finish and a page that was loaded again don't show."""
    def why():
        answers = [client.get(f'/api/progress/{step}').json for step in ('rank', 'finish')]
        reasons = {answer['without_dedup'] for answer in [*answers, choose(client)]}
        assert len(reasons) == 1
        return reasons.pop()
    assert why() == ''
    start(client, 'rank', deduped)
    assert why() == ''
    start(client, 'rank', deduped, pairs='raw', suggest_brighter=True)
    assert why() == 'RAW+JPG pairs changed since Dedup'
    start(client, 'finish', deduped)
    choose(client, pairs='both')             # which doesn't change what was ranked
    assert why() == 'RAW+JPG pairs changed since Dedup'
    start(client, 'rank', deduped, type='heic')                 # there is none
    assert why() == ''
    mark(client, deduped / 'one.jpg', 'blurry')
    start(client, 'rank', deduped, type='all')
    assert why() == 'Cull changed'
    start(client, 'dedup', deduped)
    start(client, 'rank', deduped)
    assert why() == ''


def test_a_ranking_without_any_dedup_says_nothing_about_it(three, client):
    start(client, 'cull', three)
    assert start(client, 'rank', three)['without_dedup'] == ''


def test_a_changed_mark_is_the_reason_that_rank_names(deduped, client):
    """One note is enough, because one Dedup cures both."""
    mark(client, deduped / 'one.jpg', 'blurry')
    status = start(client, 'rank', deduped, type='raw')['status']
    assert ' · Cull changed, run Dedup again to leave out duplicates · ' in status
    assert status.count('run Dedup again') == 1 and 'since Dedup' not in status


def test_dedup_again_with_the_new_setting(deduped, client):
    assert 'run Dedup again' in start(client, 'rank', deduped, type='raw')['status']
    start(client, 'dedup', deduped, type='raw')
    ranked = start(client, 'rank', deduped, type='raw')
    assert names(ranked) == ['shot.rw2']
    assert 'dedup survivors' in ranked['status'] and 'run Dedup again' not in ranked['status']


def test_dedup_remembers_the_settings_that_it_started_with(deduped, client, threads):
    """Not those that the app holds when it ends: the user can change them meanwhile."""
    threads.hold()
    request = {'folder': str(deduped), 'type': 'all'}
    assert client.post('/api/run/dedup', json=request).json == {'ok': True}
    client.post('/api/weights', json={'type': 'raw'})
    threads.release()
    assert sorted(names(wait_until_done(client, 'dedup'))) == ['one.jpg', 'shot.jpg', 'two.jpg']
    status = start(client, 'rank', deduped, type='raw')['status']
    assert f'The file type{AGAIN}' in status and 'dedup survivors' not in status
    assert 'dedup survivors' in start(client, 'rank', deduped, type='all')['status']


@pytest.mark.parametrize('step', STEPS)
def test_a_result_has_the_settings_that_its_step_started_with(three, client, app, model, threads,
                                                              step):
    prepare(client, step, three)
    threads.hold()
    request = {'folder': str(three), 'topn': 7, 'suggest_brighter': True}
    assert client.post(f'/api/run/{step}', json=request).json == {'ok': True}
    started_with = app.state['settings']
    client.post('/api/weights', json={'topn': 8, 'type': 'jpg', 'similarity': 0.9})
    threads.release()
    assert wait_until_done(client, step)['outcome'] == 'finished'
    assert app.state[step]['settings'] == started_with != app.state['settings']


def test_nothing_of_the_new_file_type(deduped, client):
    assert start(client, 'rank', deduped, type='heic')['status'] == 'No HEIC images to rank'


def test_similar_photos_stay_without_a_dedup_that_fits(tmp_path, client):
    """That is what the note is about."""
    folder, photo = tmp_path / 'photos', scene(1)
    save(folder / 'a.jpg', photo)
    photo.putpixel((0, 0), (1, 2, 3))
    save(folder / 'b.jpg', photo)
    start(client, 'cull', folder)
    assert len(names(start(client, 'dedup', folder))) == 1
    assert len(names(start(client, 'rank', folder))) == 1
    ranked = start(client, 'rank', folder, type='jpg')
    assert sorted(names(ranked)) == ['a.jpg', 'b.jpg'] and 'run Dedup again' in ranked['status']


def test_another_spelling_of_the_folder(tmp_path, client):
    folder = tmp_path / 'photos'
    save(folder / 'sharp.jpg', scene(1))
    save(folder / 'sharp too.jpg', scene(2))
    save(folder / 'blurry.jpg', blurred(scene(9)))
    culled = start(client, 'cull', folder)
    assert culled['stats']['blurry'] == 1
    ranked = start(client, 'rank', f'{folder}/')
    assert sorted(names(ranked)) == ['sharp too.jpg', 'sharp.jpg']


# ----------------------------------------------------------- the same folder under another name

@pytest.fixture
def three(tmp_path):
    """Two sharp photos and a blurry one."""
    folder = tmp_path / 'photos'
    save(folder / 'sharp.jpg', scene(1))
    save(folder / 'sharp too.jpg', scene(2))
    save(folder / 'blurry.jpg', blurred(scene(9)))
    return folder


def ranked_folder(client):
    return client.get('/api/state').json['ranked_folder']


def test_a_link_to_the_folder(three, tmp_path, client):
    link = link_to(tmp_path / 'link', three)
    start(client, 'cull', three)
    ranked = start(client, 'rank', link)
    assert sorted(names(ranked)) == ['sharp too.jpg', 'sharp.jpg']
    assert ranked['folder'] == str(link)


@pytest.fixture
def moved_link(three, tmp_path, client):
    """A link, and a function that lets it point to another folder. That has photos of the same
    names as `three`, all of them sharp."""
    other = tmp_path / 'other'
    for seed, name in enumerate(('sharp.jpg', 'sharp too.jpg', 'blurry.jpg'), 4):
        save(other / name, scene(seed))
    link = link_to(tmp_path / 'link', three)

    def move():
        link.unlink()
        return link_to(link, other)
    return link, move, other


ALL_THREE = ['blurry.jpg', 'sharp too.jpg', 'sharp.jpg']


@pytest.mark.parametrize('by_link', [False, True], ids=['its own name', 'the link'])
@pytest.mark.parametrize('steps', [['cull'], ['dedup'], ['cull', 'dedup']], ids=' '.join)
def test_a_link_that_points_to_another_folder_since(three, client, moved_link, steps, by_link):
    """A result is of the folder that the link pointed to when its step started."""
    link, move, other = moved_link
    for step in steps:
        start(client, step, link)
    move()
    ranked = start(client, 'rank', link if by_link else other)
    assert sorted(names(ranked)) == ALL_THREE
    assert 'ranked 3 all photos' in ranked['status'] and 'Dedup again' not in ranked['status']


def test_the_folder_that_a_link_pointed_to(three, client, moved_link):
    """The results are still those of that folder, under its own name."""
    link, move, other = moved_link
    start(client, 'cull', link)
    move()
    assert sorted(names(start(client, 'rank', three))) == ['sharp too.jpg', 'sharp.jpg']


def test_a_ranking_of_a_link_that_points_to_another_folder_since(three, client, moved_link, model):
    link, move, other = moved_link
    start(client, 'rank', link, suggest_brighter=True)
    move()
    refused = client.post('/api/run/finish', json={'folder': str(link)})
    assert refused.status_code == 400 and refused.json['error'] == 'Rank this folder first'
    # The page compares names, so it would show that ranking as the one of this Cull.
    start(client, 'cull', link)
    assert ranked_folder(client) is None


def test_a_mark_after_a_link_points_to_another_folder(three, client, moved_link):
    """A Cull of the other folder has nothing to do with the ranking."""
    link, move, other = moved_link
    for step in ('dedup', 'rank'):
        start(client, step, link)
    move()
    start(client, 'cull', other)
    mark(client, other / 'sharp.jpg', 'blurry')
    assert not client.get('/api/progress/rank').json['cull_changed']
    assert 'dedup survivors' in start(client, 'rank', three)['status']


def test_another_case_of_the_folder(three, tmp_path, client):
    other = tmp_path / 'PHOTOS'
    if not other.is_dir():
        pytest.skip('this system keeps case apart')
    start(client, 'cull', three)
    ranked = start(client, 'rank', other)
    assert sorted(names(ranked)) == ['sharp too.jpg', 'sharp.jpg']
    assert ranked['folder'] == str(other)


def test_two_folders_whose_names_differ_in_case(three, tmp_path, client):
    other = tmp_path / 'PHOTOS'
    if other.is_dir():
        pytest.skip('this system ignores case')
    save(other / 'blurry.jpg', blurred(scene(9)))
    start(client, 'cull', three)
    assert names(start(client, 'rank', other)) == ['blurry.jpg']


@pytest.mark.parametrize('step', ['cull', 'dedup'])
def test_an_earlier_step_replaces_the_ranking(three, client, step):
    start(client, 'rank', three)
    assert ranked_folder(client) == str(three)
    start(client, step, f'{three}/')
    assert ranked_folder(client) is None
    start(client, 'rank', three)
    assert ranked_folder(client) == str(three)


def test_a_mark_under_another_name(three, client):
    start(client, 'cull', three)
    for step in ('dedup', 'rank'):
        progress = start(client, step, f'{three}/')
    assert not progress['cull_changed'] and 'dedup survivors' in progress['status']
    mark(client, three / 'sharp.jpg', 'blurry')
    assert client.get('/api/progress/rank').json['cull_changed']
    ranked = start(client, 'rank', f'{three}/')
    assert names(ranked) == ['sharp too.jpg']
    assert 'Cull changed, run Dedup again' in ranked['status']


def test_the_answers_keep_the_name_of_the_request(three, client, model, threads):
    """The page compares it with the one that it sent, as text."""
    asked = f'{three}/'
    threads.hold()
    request = {'folder': asked, 'suggest_brighter': True}
    assert client.post('/api/run/rank', json=request).json == {'ok': True}
    held = client.get('/api/state').json
    assert (held['folder'], held['running_folder']) == (asked, asked)
    refused = client.post('/api/run/cull', json={'folder': str(three)})
    assert refused.status_code == 409 and refused.json['folder'] == asked
    threads.release()
    assert wait_until_done(client, 'rank')['folder'] == asked
    assert ranked_folder(client) == asked
    # And the search for improvements accepts the other name.
    assert start(client, 'finish', three)['folder'] == asked


def ranges(client, folder):
    return client.get('/api/ranges', query_string={'folder': str(folder)}).json


NO_RANGES = dict.fromkeys(('dedup', 'rank', 'people'), {'used': None, 'next': None, 'from': None})


def test_the_ranges_for_another_name(three, client, model):
    for step in ('dedup', 'rank', 'people'):
        start(client, step, three)
    known = ranges(client, three)
    assert all(known[step]['used'] for step in ('dedup', 'rank', 'people'))
    assert known['rank']['from'] == 'dedup'
    assert ranges(client, f'{three}/') == known
    for other in ('', three.parent, 'a\0b'):
        assert ranges(client, other) == NO_RANGES, other


def test_the_ranges_for_a_link(three, tmp_path, client):
    """The app doesn't look where a name points to before a step was started for it."""
    link = link_to(tmp_path / 'link', three)
    start(client, 'cull', three)
    assert ranges(client, link) == NO_RANGES
    start(client, 'dedup', link)
    known = ranges(client, link)
    assert known['dedup']['used'] and known['dedup']['from'] == known['rank']['from'] == 'cull'
    assert ranges(client, three) == known


def test_the_ranges_for_a_link_that_points_to_another_folder_since(three, client, moved_link):
    """Those of the folder that the last step under this name was about."""
    link, move, other = moved_link
    start(client, 'cull', link)
    move()
    start(client, 'dedup', link)
    known = ranges(client, link)
    assert known['dedup'] == {'used': {'start': None, 'end': None}, 'next': None, 'from': None}
    assert known['rank']['from'] == 'dedup'
    assert start(client, 'rank', link)['range'] == known['rank']['next']
    # No step was started under these names, and the app doesn't look them up.
    assert ranges(client, three) == ranges(client, other) == NO_RANGES


def test_asking_for_ranges_looks_nothing_up(three, client, monkeypatch):
    """Any page in the browser can send this request, and on Windows, looking up a name such as
    //server/share makes the system contact that computer."""
    for step in ('cull', 'dedup', 'rank'):
        start(client, step, three)
    asked, looked_up = ('//other.invalid/share', r'\\other.invalid\share', f'{three}/',
                        three, three.parent / 'PHOTOS', three / 'inner' / '..'), []

    def note(name, function):
        def noting(*args, **options):
            looked_up.append((name, args))
            return function(*args, **options)
        return noting
    with monkeypatch.context() as patch:
        for module, names_ in ((os.path, ('realpath', 'samefile', 'isdir', 'isfile', 'exists',
                                          'lexists', 'islink')),
                               (os, ('stat', 'lstat', 'readlink', 'listdir', 'scandir'))):
            for name in names_:
                patch.setattr(module, name, note(name, getattr(module, name)))
        answers = [ranges(client, name) for name in asked]
        assert not looked_up
    assert answers[0] == answers[1] == NO_RANGES
    assert answers[2] == answers[3] and answers[3]['rank']['used']
