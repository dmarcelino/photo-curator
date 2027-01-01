"""Each kind of improvement in the list of curator/improvements.py is complete: what it needs is
checked, and the page and the command line have it. A new kind is tested here too. What only one
kind does is in the tests for crops and for brighter versions."""

import json
import shutil

import pytest

from curator import cli, models
from curator.improvements import KINDS, entries_of

each_kind = pytest.mark.parametrize('kind', KINDS, ids=lambda kind: kind.name)


@pytest.fixture
def damage(tmp_path, monkeypatch):
    """Damage a model file in a copy of those that are part of the app. Returns its name."""
    included = shutil.copytree(models.INCLUDED, tmp_path / 'included')
    monkeypatch.setattr(models, 'INCLUDED', included)

    def damage(entry):
        (included / entry.files[0].name).write_bytes(b'damaged')
        return entry.files[0].name
    return damage


def checks(capsys):
    """{name: (result, explanation)} of what `doctor` checks."""
    capsys.readouterr()
    assert cli.main(['doctor', '--json']) == 0
    return {c['name']: (c['result'], c['detail'])
            for c in json.loads(capsys.readouterr().out)['checks']}


@each_kind
def test_doctor(kind, capsys, damage):
    """It says for each kind whether one of its models is damaged."""
    assert checks(capsys)[kind.feature] == ('ok', 'can be used')
    for entry in reversed(entries_of(KINDS)):        # the last one is for all kinds
        name = damage(entry)
        result, detail = checks(capsys)[kind.feature]
        if entry in kind.entries():
            assert result == 'warning' and name in detail
            assert 'Download Photo Curator again.' in detail and 'models install' not in detail
        else:
            assert (result, detail) == ('ok', 'can be used')
