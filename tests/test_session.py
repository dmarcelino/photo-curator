"""What a step can build on, and the selection, as rules about what the app remembers: without a
request and mostly without photos.

This file and web/session.py don't import Flask, but conftest.py does, through web/app.py. So these
tests would not notice if web/session.py needed it. What notices that is
test_only_the_routes_need_flask in test_package.py, which looks in a new process, and
test_only_the_module_with_the_routes_knows_flask in test_architecture.py, which reads the imports."""

import os
from dataclasses import replace
from types import SimpleNamespace

import pytest

from curator.pipeline import defaults
from curator.ranking import PhotoScoreV3
from web import session
from web.session import state

MORNING = {'start': '2024-06-01T00:00', 'end': '2024-06-01T12:00'}
EVENING = {'start': '2024-06-01T18:00', 'end': None}


def done(step, folder, **fields):
    """The entry of a step that has finished for a folder."""
    state[step].update({'place': str(folder), 'src_folder': str(folder), 'complete': True,
                        'settings': defaults(), **fields})


@pytest.fixture
def folder(tmp_path):
    (tmp_path / 'photos').mkdir()
    return str(tmp_path / 'photos')


# ---------------------------------------------------------- what a step can build on

@pytest.mark.parametrize('before, expected', [
    ([], {'cull': None, 'dedup': None, 'rank': None, 'people': None}),
    (['cull'], {'cull': None, 'dedup': 'cull', 'rank': 'cull', 'people': 'cull'}),
    (['dedup'], {'cull': None, 'dedup': None, 'rank': 'dedup', 'people': None}),
    (['cull', 'dedup'], {'cull': None, 'dedup': 'cull', 'rank': 'cull', 'people': 'cull'}),
])
def test_whose_dates_a_step_uses(folder, tmp_path, before, expected):
    dates = {'cull': MORNING, 'dedup': EVENING}
    for step in before:
        done(step, folder, settings=replace(defaults(), **dates[step]), kept_paths=['a.jpg'])
    assert {step: session.range_from(step, folder, defaults()) for step in expected} == expected
    for step, source in expected.items():
        used = session._range_for(step, folder, defaults(), {'start': None, 'end': '2020-01-01'})
        assert used == (dates[source] if source else {'start': None, 'end': '2020-01-01'})
    # The results of this folder say nothing about another one.
    assert not any(session.range_from(step, str(tmp_path), defaults()) for step in expected)


def test_without_any_dates_all_photos_are_used(folder):
    assert session._range_for('cull', folder, defaults(), None) == session.ALL_DATES


@pytest.mark.parametrize('changed, asked, reason', [
    ({}, {}, ''),
    ({'outdated': True}, {}, 'Cull changed'),
    ({'outdated': True}, {'type': 'raw'}, 'Cull changed'),          # one Dedup cures both
    ({}, {'top': 5, 'strictness': 1.3, 'similarity': 0.9}, ''),
    ({'complete': False}, {}, None),
    ({'kept_paths': []}, {}, None),
])
def test_when_rank_builds_on_dedup(folder, changed, asked, reason):
    done('dedup', folder, **{'kept_paths': ['a.jpg'], **changed})
    settings = replace(defaults(), **asked)
    assert session._changed_since_dedup(folder, settings) == reason
    assert session._usable_dedup(folder, settings) == (reason == '')


@pytest.mark.parametrize('asked', [{'type': 'raw'}, {'pairs': 'jpg'},
                                   {'type': 'raw', 'pairs': 'jpg'}])
def test_rank_says_which_setting_changed_since_dedup(folder, asked):
    done('dedup', folder, kept_paths=['a.jpg'])
    labels = [session.SETTINGS[name].label for name in asked]
    assert session._changed_since_dedup(folder, replace(defaults(), **asked)) == (
        f"{' and '.join(labels)} changed since Dedup")
    assert session.range_from('rank', folder, replace(defaults(), **asked)) is None


@pytest.mark.parametrize('cull, expected', [
    ({'complete': True}, ['a.jpg', 'c.jpg']),               # in the order of the folder
    ({'complete': True, 'sharp_paths': []}, []),            # all blurry, which counts
    ({'complete': False}, None),
])
def test_what_cull_kept(folder, cull, expected):
    done('cull', folder, **{'sharp_paths': ['c.jpg', 'gone.jpg', 'a.jpg'], **cull})
    analysis = SimpleNamespace(folder=folder, photos=dict.fromkeys(['a.jpg', 'b.jpg', 'c.jpg']))
    hands_on = session._culled_with(analysis)
    assert (hands_on and hands_on(())) == expected
    if hands_on:                             # for a Dedup, to compare with later
        assert hands_on.keeps == frozenset(state['cull']['sharp_paths'])


def test_what_cull_kept_in_another_folder(folder, tmp_path):
    done('cull', folder, sharp_paths=['a.jpg'])
    analysis = SimpleNamespace(folder=str(tmp_path), photos={'a.jpg': None})
    assert session._culled_with(analysis) is None


@pytest.mark.parametrize('elsewhere', [False, True])
def test_a_new_cull_outdates_the_dedup_of_that_folder(folder, tmp_path, elsewhere):
    done('dedup', folder, kept_paths=['a.jpg'])
    session._outdate_dedup(str(tmp_path) if elsewhere else folder)
    assert state['dedup']['outdated'] != elsewhere


@pytest.mark.parametrize('now, elsewhere, reason', [
    (['a.jpg', 'b.jpg'], False, ''),
    (['b.jpg', 'a.jpg'], False, ''),                        # the order says nothing
    (['a.jpg'], False, 'Cull changed'),
    (['a.jpg', 'b.jpg', 'c.jpg'], False, 'Cull changed'),
    (['a.jpg'], True, ''),                                  # the Cull of another folder
])
def test_a_dedup_is_compared_with_what_cull_hands_on_now(folder, tmp_path, now, elsewhere, reason):
    done('dedup', folder, kept_paths=['a.jpg'], from_cull=frozenset(['a.jpg', 'b.jpg']))
    done('cull', str(tmp_path) if elsewhere else folder, sharp_paths=now)
    assert session._changed_since_dedup(folder, defaults()) == reason


def test_a_dedup_without_a_cull_is_not_compared_with_one(folder):
    done('dedup', folder, kept_paths=['a.jpg'])
    state['cull'].update(place=folder, src_folder=folder, sharp_paths=['b.jpg'])
    assert session._changed_since_dedup(folder, defaults()) == ''


def test_when_finish_can_start(folder, tmp_path):
    asked = replace(defaults(), suggest_crops=True)
    assert session.finish_problem(folder, asked) == 'Rank this folder first'
    done('rank', folder, scores=[PhotoScoreV3('a.jpg', 'a.jpg')])
    assert session.finish_problem(folder, asked) is None
    assert session.finish_problem(str(tmp_path), asked) == 'Rank this folder first'
    assert 'Switch on' in session.finish_problem(folder, replace(
        asked, suggest_crops=False, suggest_brighter=False))


# --------------------------------------------------------------------- the selection

@pytest.fixture
def ranked(folder):
    """Four photos: a.jpg is the best one, and d.jpg the one with the best colours."""
    done('rank', folder, total=4, photos=dict.fromkeys(f'{name}.jpg' for name in 'abcd'), scores=[
        PhotoScoreV3(name, f'{folder}/{name}', *[score] * 3, color, score)
        for name, score, color in (('c.jpg', 50, 50), ('a.jpg', 90, 40), ('d.jpg', 20, 100),
                                   ('b.jpg', 70, 60))])
    return folder


def shown():
    return [photo['name'] for photo in session.ranking()['photos']]


def decided(folder, **choices):
    """What the user decided about the photos of a folder, each by its name without `.jpg`."""
    state['decided'][str(folder)] = {f'{name}.jpg': choice for name, choice in choices.items()}


def choose(**settings):
    state['settings'] = replace(state['settings'], **settings)


def test_the_best_come_first(ranked):
    choose(top=3)
    assert shown() == ['a.jpg', 'b.jpg', 'c.jpg']
    assert [photo['rank'] for photo in session.ranking()['photos']] == [1, 2, 3]
    choose(top=1)
    assert shown() == ['a.jpg']


def test_the_weights_decide(ranked):
    choose(top=1, weights={**dict.fromkeys(defaults().weights, 0), 'color': 1})
    assert shown() == ['d.jpg']


def test_a_photo_removed_in_rank_and_one_in_finish(ranked):
    """In Rank, the next photo takes its place. In Finish, nothing does."""
    choose(top=2)
    decided(ranked, a='removed')
    assert shown() == ['b.jpg', 'c.jpg']
    decided(ranked, a='removed', b='removed')
    state['taken_out'] = frozenset({f'{ranked}/b.jpg'})
    assert shown() == ['c.jpg']
    answer = session.ranking()
    assert (answer['removed'], answer['taken_out']) == (2, 1)
    assert answer['decisions'] == {'included': [], 'removed': [
        os.path.join(ranked, 'a.jpg'), os.path.join(ranked, 'b.jpg')]}   # as the system writes them
    # One that is gone from the folder can't be restored, so it isn't counted.
    decided(ranked, a='removed', b='removed', gone='removed')
    assert session.ranking()['removed'] == 2
    decided(ranked, a='removed', b='removed')
    # A gap is only left by a photo that is still removed.
    decided(ranked, a='removed')
    assert shown() == ['b.jpg', 'c.jpg'] and session.ranking()['taken_out'] == 0


def test_included_photos_take_their_places(ranked):
    choose(top=2)
    decided(ranked, d='included')
    assert shown() == ['a.jpg', 'd.jpg'] and session.ranking()['only_included'] is None
    decided(ranked, b='included', c='included', d='included')
    assert shown() == ['b.jpg', 'c.jpg', 'd.jpg'] and session.ranking()['only_included'] == 3
    decided(ranked, b='included', c='included', d='removed')
    assert shown() == ['b.jpg', 'c.jpg'] and session.ranking()['only_included'] is None


def test_an_export_has_the_photos_that_are_shown(ranked):
    choose(top=2)
    decided(ranked, a='removed')
    folder, paths, crops, brighter = session.to_export(3)
    assert (folder, paths) == (ranked, [f'{ranked}/{name}' for name in ('b.jpg', 'c.jpg', 'd.jpg')])
    assert not crops and not brighter
    assert state['settings'].top == 2        # it has a number of its own


def test_nothing_was_ranked():
    answer = session.ranking()
    assert (answer['folder'], answer['photos'], answer['coverage']) == (None, [], None)
    assert session.to_export(5)[:2] == (None, [])


@pytest.mark.parametrize('found, text', [
    ({}, 'crops and brighter versions'), ({'searched': {'a.jpg', 'b.jpg'}}, 'brighter versions'),
    ({'searched': {'a.jpg', 'b.jpg'}, 'brighter_searched': {'a.jpg', 'b.jpg', 'c.jpg'}}, '')])
def test_what_was_not_searched_yet(ranked, found, text):
    choose(top=2, suggest_crops=True, suggest_brighter=True)
    state['rank']['search'].update(found)
    message = session.ranking()['not_searched']
    assert f'has not looked for {text} in all' in message if text else not message


# ------------------------------------------------------------ what the app refuses

def test_what_the_app_no_longer_has(ranked):
    """It says so, and changes nothing."""
    photo = SimpleNamespace(name='a.jpg')
    for answer, status in (session.set_tier(f'{ranked}/a.jpg', 'blurry'),
                           session.ignore_faces([{'path': f'{ranked}/a.jpg', 'number': 0}], True),
                           session.accept_crop(photo, 'same'),
                           session.accept_brighter(photo, 'full')):
        assert status == 404 and set(answer) == {'error'}
    assert state['rank']['crops'] == state['rank']['brighter'] == {}
