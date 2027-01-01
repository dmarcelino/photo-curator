"""Each kind of improvement in the list of curator/improvements.py is complete: what it needs is
checked, and the page and the command line have it. A new kind is tested here too. What only one
kind does is in the tests for crops and for brighter versions."""

import json
import shutil
from dataclasses import replace

import pytest
from fake_faces import dark_photo
from helpers import save, scene
from page_helpers import start, up_to_rank

from curator import cli, faces, improvements, measure, models, pipeline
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


@pytest.fixture
def folder(tmp_path, body_model):
    """A photo that gets a suggestion of each kind."""
    dark_photo(tmp_path / 'photos' / 'both.png', 'shadow', size=(1200, 900), start=500)
    return tmp_path / 'photos'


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


@each_kind
def test_what_the_page_says_about_damaged_models(kind, client, damage):
    def problems():
        response = client.get(f'/api/{kind.name}/problems')
        assert response.status_code == 200
        return response.json['problems']
    assert problems() == []
    for count, entry in enumerate(kind.entries(), 1):
        name = damage(entry)
        assert len(problems()) == count and sum(name in problem for problem in problems()) == 1


def option(kind):
    return '--' + kind.setting.replace('_', '-')


@each_kind
def test_run_stops_if_a_model_is_damaged(kind, command, damage, tmp_path):
    save(tmp_path / 'photos' / 'a.png', scene(1))
    for entry in reversed(kind.entries()):
        name = damage(entry)
        code, document, _ = command(tmp_path / 'photos', option(kind))
        assert code == 1 and document['photos'] == []
        assert f"{kind.feature} can't be used: {name}" in document['message']


@each_kind
def test_the_result_of_run(kind, folder, command):
    code, document, _ = command(folder, option(kind))
    counts, (one,) = document['counts'], document['photos']
    assert code == 0 and 'suggested' in one.values() and document['warnings'] == []
    assert {key: n for key, n in counts.items() if key.endswith('suggested')} == {
        f'{kind.name} suggested': 1}
    assert 'With a suggestion for a' in document['message']


@each_kind
def test_finish_on_the_page(kind, folder, client):
    up_to_rank(client, folder)
    answer = start(client, 'finish', folder, **{kind.setting: True})
    assert answer['status'].startswith(f'Done · looked for {kind.what} in 1 photo')
    (one,) = answer['photos']
    assert one[kind.name] and answer['not_searched'] == ''


@each_kind
def test_a_photo_that_cannot_be_searched(kind, folder, command, client, monkeypatch):
    """Both front ends say so, and the other kinds go on."""
    def fails(store, photo, step, *how):
        if step == kind.measurement()[0]:
            raise measure.PhotoProblem('an odd photo')
        return measure.measure(store, photo, step, *how)
    monkeypatch.setattr(pipeline, 'measure', fails)
    _, document, _ = command(folder, *map(option, KINDS))
    others = {other.name for other in KINDS if other is not kind}
    assert {name for name in (k.name for k in KINDS)
            if document['counts'][f'{name} suggested']} == others
    assert len(document['warnings']) == 1
    up_to_rank(client, folder)
    answer = start(client, 'finish', folder, **{k.setting: True for k in KINDS})
    assert f"couldn't look for {kind.what} in 1 photo" in answer['status']
    assert answer['status'].count("couldn't look for") == 1
    assert {k.name for k in KINDS if k.name in answer['photos'][0]} == others


@pytest.fixture
def without_faces(monkeypatch):
    """No photo can be searched for faces."""
    def fails(store, photo, step, *how):
        if step == faces.FINDER.step:
            raise measure.PhotoProblem('an odd photo')
        return measure.measure(store, photo, step, *how)
    monkeypatch.setattr(pipeline, 'measure', fails)


@each_kind
def test_run_says_which_photos_could_not_be_searched_for_faces(kind, folder, command,
                                                               without_faces):
    """Also if only the search for improvements looked for them."""
    code, document, _ = command(folder, option(kind))
    assert code == 0 and '1 photo could not be searched for faces.' in document['warnings']


def test_run_says_it_once_for_all_kinds(folder, command, without_faces):
    _, document, _ = command(folder, *map(option, KINDS))
    assert len(document['warnings']) == 1


def test_a_kind_that_the_page_has_no_place_for(folder, client, app, monkeypatch):
    """Finish ends as failed, like with any other error, and the page doesn't wait forever."""
    kind = replace(KINDS[0], name='unknown')
    up_to_rank(client, folder)
    monkeypatch.setattr(improvements, 'KINDS', (*KINDS, kind))
    answer = start(client, 'finish', folder, **{kind.setting: True})
    assert app.state['finish']['outcome'] == 'failed'
    assert answer['status'].startswith('Error') and not answer['running']
