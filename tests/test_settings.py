"""The one definition of the settings in curator/pipeline.py: their defaults and limits. That the
page and the command line use them is in test_cli.py, and that the page's server refuses what is
outside them in test_invalid_requests.py. And which results a setting makes outdated. What Rank
does then is in test_earlier_results.py."""

import json
from dataclasses import fields, replace

import pytest
from step_helpers import STEPS

from curator import faces, pipeline
from curator.pipeline import DEFAULT_WEIGHTS, MAKES_OUTDATED, SETTINGS, Settings


@pytest.fixture
def other_model(model, monkeypatch):
    """Another entry for telling faces apart than the one that was there when pipeline.py was
    loaded."""
    monkeypatch.setattr(faces, 'CURRENT', replace(faces.CURRENT, alike=0.45,
                                                  alike_range=(0.35, 0.55)))


def test_every_field_is_in_the_table():
    """The export's request names the profile and whether the files keep their names, and each
    step has its own range of dates."""
    elsewhere = {'profile', 'original_names', 'start', 'end'}
    assert {field.name for field in fields(Settings)} == {*SETTINGS, *elsewhere}
    assert not elsewhere & {*SETTINGS}
    assert all(name == setting.name for name, setting in SETTINGS.items())


def test_the_defaults(other_model):
    assert Settings().alike != 0.45
    assert pipeline.defaults() == Settings(alike=0.45)


def test_the_limits(other_model):
    assert {name: pipeline.limits_of(name) for name, setting in SETTINGS.items()
            if setting.kind in ('number', 'whole', 'weights')} == {
        'strictness': (0.6, 1.6), 'similarity': (0.5, 0.95), 'weights': (0, 50), 'top': (1, 500),
        'people_coverage': (0, 10), 'alike': (0.35, 0.55)}


def test_what_the_page_gets(other_model):
    described = pipeline.described()
    assert described == {
        'strictness': {'default': 1.0, 'min': 0.6, 'max': 1.6},
        'adaptive': {'default': True},
        'rescue': {'default': True},
        'similarity': {'default': 0.8, 'min': 0.5, 'max': 0.95},
        'type': {'default': 'all'},
        'pairs': {'default': 'both', 'choices': ['both', 'raw', 'jpg']},
        'weights': {'default': DEFAULT_WEIGHTS, 'min': 0, 'max': 50},
        'topn': {'default': 50, 'min': 1, 'max': 500},
        'people_coverage': {'default': 0, 'min': 0, 'max': 10},
        'alike': {'default': 0.45, 'min': 0.35, 'max': 0.55},
        'suggest_crops': {'default': False},
        'suggest_brighter': {'default': False}}
    assert json.loads(json.dumps(described)) == described


# ------------------------------------------------------------- the values of a request

HELD = Settings(strictness=1.3, type='raw', top=20, weights={**DEFAULT_WEIGHTS, 'color': 40})


@pytest.mark.parametrize('asked, field, value', [
    *(({name: value}, name, value) for name, both in (
        ('strictness', (0.6, 1.6)), ('similarity', (0.5, 0.95)), ('alike', (0.3, 0.6)))
      for value in both),
    ({'strictness': 1}, 'strictness', 1.0),
    ({'topn': 1}, 'top', 1), ({'topn': 500}, 'top', 500), ({'topn': 7.0}, 'top', 7),
    *(({'people_coverage': value}, 'people_coverage', value) for value in (0, 1, 2, 10)),
    ({'people_coverage': 3.0}, 'people_coverage', 3),
    *(({name: value}, name, value) for value in (True, False) for name in (
        'adaptive', 'rescue', 'suggest_crops', 'suggest_brighter')),
    *(({'pairs': value}, 'pairs', value) for value in ('both', 'raw', 'jpg')),
    *(({'type': value}, 'type', value.lower()) for value in (
        'all', 'RAW', 'jpg', 'heic', 'EXT:NEF', 'ext:heic', 'ext:jpg')),
    ({'weights': {'sharpness': 0, 'color': 50}}, 'weights',
     {**DEFAULT_WEIGHTS, 'sharpness': 0, 'color': 50}),
    ({'weights': {'sharpness': 5.0}}, 'weights', {**HELD.weights, 'sharpness': 5}),
    ({'weights': {}}, 'weights', HELD.weights),
])
def test_a_valid_value_takes_the_place_of_the_held_one(asked, field, value):
    settings, why = pipeline.changed(HELD, asked)
    assert why is None and settings == replace(HELD, **{field: value})
    used = getattr(settings, field)
    assert type(used) is type(value)
    if field == 'weights':
        assert {type(weight) for weight in used.values()} == {int}


@pytest.mark.parametrize('asked, why', [
    *(({'strictness': value}, 'Strictness must be from 0.6 to 1.6') for value in (
        0.59, 1.61, 99, -3, 0, float('nan'), float('inf'), '1', 'x', None, True, [1], {})),
    ({'similarity': 0.49}, 'Similarity must be from 0.5 to 0.95'),
    ({'similarity': 0.96}, 'Similarity must be from 0.5 to 0.95'),
    ({'alike': 0.61}, 'How alike must be from 0.3 to 0.6'),
    *(({'topn': value}, 'TOP N must be a whole number from 1 to 500') for value in (
        0, 501, -1, 100000, 7.5, float('nan'), float('inf'), 10 ** 400, '7', 'x', None, True)),
    *(({'rescue': value}, 'Quality rescue must be true or false') for value in (
        0, 1, 'yes', '', None, [])),
    ({'adaptive': 1}, 'Adaptive thresholds must be true or false'),
    *(({'people_coverage': value}, 'People Coverage must be a whole number from 0 to 10')
      for value in (-1, 11, 2.5, float('nan'), '2', None, True, False)),
    ({'suggest_crops': 1}, 'Suggest crops must be true or false'),
    ({'suggest_brighter': 1}, 'Suggest brighter faces must be true or false'),
    *(({'pairs': value}, 'RAW+JPG pairs must be one of: both, raw, jpg') for value in (
        'neither', 'RAW', '', None, 5, ['raw'])),
    *(({'type': value}, 'The file type must be all, raw, jpg, heic or a format such as ext:nef')
      for value in ('nonsense', 'nef', 'ext:', 'ext:gif', '', None, 5, ['raw'])),
    *(({'weights': value}, 'The weights must be given by name, with: aesthetic, composition, '
       'technical, sharpness, color') for value in ([20], None, 5, 'sharpness', {'contrast': 5})),
    *(({'weights': {'sharpness': value}}, 'The weight of sharpness must be a whole number from 0 '
       'to 50') for value in (-1, 51, 100, 7.5, float('nan'), '20', None, True)),
])
def test_a_value_outside_the_limits_is_refused(asked, why):
    """Also if everything else in the request is valid."""
    assert pipeline.changed(HELD, asked) == (None, why)
    assert pipeline.changed(HELD, {'rescue': False, 'suggest_crops': True, **asked}) == (None, why)


def test_the_limits_are_those_of_the_model_in_use(other_model):
    assert pipeline.changed(HELD, {'alike': 0.6}) == (None, 'How alike must be from 0.35 to 0.55')


def test_what_is_not_named_stays(other_model):
    before = replace(HELD, weights=dict(HELD.weights))
    assert pipeline.changed(HELD, {}) == (HELD, None)
    # Names that are no setting, or not any more, or the field of one that has another name.
    assert pipeline.changed(HELD, {
        'folder': '/photos', 'start': 'x', 'end': 5, 'profile': 'x', 'opt': 99, 'ftype': 'x',
        'pair': 'x', 'top': 0}) == (HELD, None)
    settings, _ = pipeline.changed(HELD, {'topn': 7, 'weights': {'sharpness': 50}})
    assert settings == replace(HELD, top=7, weights={**HELD.weights, 'sharpness': 50})
    assert HELD == before


# ---------------------------------------------------- which results a setting makes outdated

def test_every_setting_is_classified():
    """A new field of Settings needs a line in the table."""
    assert list(MAKES_OUTDATED) == [field.name for field in fields(Settings)]
    for name, steps in MAKES_OUTDATED.items():
        assert isinstance(steps, tuple) and set(steps) <= set(STEPS), name


def test_only_the_file_type_and_the_pairs_make_a_dedup_outdated():
    assert {name: steps for name, steps in MAKES_OUTDATED.items() if steps} == {
        'type': ('dedup',), 'pairs': ('dedup',)}


# Another value than HELD has, for each field.
OTHERS = {'strictness': 0.7, 'adaptive': False, 'rescue': False, 'similarity': 0.9, 'type': 'jpg',
          'pairs': 'raw', 'weights': {**DEFAULT_WEIGHTS, 'color': 41}, 'top': 21,
          'profile': 'another', 'people_coverage': 2, 'alike': 0.31, 'suggest_crops': True,
          'suggest_brighter': True, 'start': '2026-05-01T10:00:00', 'end': '2026-05-01T11:00:00'}


@pytest.mark.parametrize('changes, outdated', [
    ({}, ()),
    *(({name: value}, (name,) if name in ('type', 'pairs') else ())
      for name, value in OTHERS.items()),
    ({'pairs': 'raw', 'type': 'jpg'}, ('type', 'pairs')),        # in the order of Settings
    (OTHERS, ('type', 'pairs')),
], ids=lambda value: '+'.join(value) or 'nothing' if isinstance(value, dict) else '')
def test_what_makes_a_result_outdated(changes, outdated):
    asked = replace(HELD, **{'weights': dict(HELD.weights), **changes})
    assert pipeline.outdated_by('dedup', HELD, asked) == outdated
    assert pipeline.outdated_by('dedup', asked, HELD) == outdated
    for step in set(STEPS) - {'dedup'}:
        assert pipeline.outdated_by(step, HELD, asked) == ()
