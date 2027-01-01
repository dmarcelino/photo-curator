"""Rank starts, and empties the last ranking, while a request is reading it."""

import threading

import pytest
from fake_faces import distant_photos
from helpers import wait_until
from page_helpers import accept_crop, choose, god_mode, names, wait_until_done
from PIL import Image
from step_helpers import run_here

from curator import models
from web import session, steps


@pytest.fixture
def folder(tmp_path, body_model):
    return distant_photos(tmp_path / 'photos')


@pytest.fixture
def rank_starts_after(app, monkeypatch):
    """Let Rank start once the app has called a function, given by its name, for the first
    time. It then waits, so that the last ranking stays empty until the test ends."""
    emptied, go_on, threads = threading.Event(), threading.Event(), []

    def wait(analysis, s):
        emptied.set()
        go_on.wait(30)
        return False

    def arrange(name, folder):
        function = getattr(session, name)

        def then_start(*args, **options):
            result = function(*args, **options)
            if not threads:
                threads.append(threading.Thread(target=run_here, args=(
                    'rank', folder, app.state['settings'])))
                threads[0].start()
                emptied.wait(0.5)            # in vain if Rank has to wait for the request
            return result
        monkeypatch.setattr(session, name, then_start)
    monkeypatch.setattr(steps, '_narrow', wait)
    yield arrange
    assert emptied.wait(30)                  # after the request, nothing holds Rank up
    go_on.set()
    threads[0].join(30)
    assert not threads[0].is_alive()


@pytest.fixture
def ranked(folder, client):
    answer = god_mode(client, folder, people_coverage=True, suggest_crops=True)
    accept_crop(client, folder, 'far1.png')
    return answer


def test_the_page_asks_for_the_selection(ranked, folder, client, rank_starts_after):
    rank_starts_after('with_people', folder)
    answer = choose(client)
    assert answer['ok'] and names(answer) == names(ranked)
    assert answer['coverage']['people'] == ranked['coverage']['people'] > 0


def test_an_export_keeps_the_accepted_crops(ranked, folder, client, export, tmp_path,
                                            rank_starts_after):
    (tmp_path / 'out').mkdir()
    rank_starts_after('build_topn', folder)
    result = export(tmp_path / 'out')
    assert result['exported'] == len(names(ranked))
    (exported,) = (tmp_path / 'out').glob('*/*_far1.jpg')
    with Image.open(folder / 'far1.png') as whole, Image.open(exported) as cropped:
        assert cropped.width < whole.width and cropped.height < whole.height


# ------------------------------------------------------------------------- Stop at the start

def stopped(client):
    """Whether Rank ended because of Stop."""
    return wait_until_done(client, 'rank')['status'].startswith('Stopped')


def test_stop_while_rank_waits_for_a_request(ranked, folder, client, app):
    answers = []

    def begin():
        answers.append(client.post('/api/run/rank', json={'folder': str(folder)}).json)
    starting = threading.Thread(target=begin)
    with session._ranking_lock:              # as if a request was reading the last ranking
        starting.start()
        wait_until(lambda: app.state['rank']['running'])
        assert client.post('/api/stop/rank').json == {'ok': True}
        assert app.state['rank']['scores'] and not answers           # it does wait
    starting.join(30)
    assert answers == [{'ok': True}] and stopped(client)


def test_stop_while_rank_loads_the_model(ranked, folder, client, monkeypatch):
    load = models.load

    def slowly(entry):
        assert client.post('/api/stop/rank').json == {'ok': True}
        return load(entry)
    monkeypatch.setattr(models, 'load', slowly)
    assert client.post('/api/run/rank', json={'folder': str(folder)}).json == {'ok': True}
    assert stopped(client)


def test_rank_after_a_stopped_one(ranked, folder, client, app):
    app.state['rank']['cancel'] = True
    assert client.post('/api/run/rank', json={'folder': str(folder)}).json == {'ok': True}
    assert not stopped(client)
