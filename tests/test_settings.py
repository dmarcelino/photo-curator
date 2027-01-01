"""The one definition of the settings in curator/pipeline.py: their defaults and limits. That the
page and the command line use them is in test_cli.py, and that the page's server refuses what is
outside them in test_invalid_requests.py."""

import json
from dataclasses import fields, replace

import pytest

from curator import faces, pipeline
from curator.pipeline import DEFAULT_WEIGHTS, SETTINGS, Settings


@pytest.fixture
def other_model(model, monkeypatch):
    """Another entry for telling faces apart than the one that was there when pipeline.py was
    loaded."""
    monkeypatch.setattr(faces, 'CURRENT', replace(faces.CURRENT, alike=0.45,
                                                  alike_range=(0.35, 0.55)))


def test_every_field_is_in_the_table():
    """The export's request names the profile, and each step has its own range of dates."""
    elsewhere = {'profile', 'start', 'end'}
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
        'alike': (0.35, 0.55)}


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
        'people_coverage': {'default': False},
        'alike': {'default': 0.45, 'min': 0.35, 'max': 0.55},
        'suggest_crops': {'default': False},
        'suggest_brighter': {'default': False}}
    assert json.loads(json.dumps(described)) == described
