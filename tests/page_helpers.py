"""Using the page the way its script does: the requests, waiting for what they start, and
reading the answers."""

import io
import time

import pytest
from PIL import Image

import photo_curator
from curator import store


def start(client, step, folder, **options):
    """Run a step like the page does, and wait for the end. Returns the progress."""
    response = client.post(f'/api/run/{step}', json={'folder': str(folder), **options})
    assert response.json == {'ok': True}
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        progress = client.get(f'/api/progress/{step}').json
        if not progress['running'] and progress['status'] != 'Idle':
            return progress
        time.sleep(0.01)
    pytest.fail(f'{step} did not finish: {progress}')


def up_to_rank(client, folder, **options):
    for step in ('cull', 'dedup'):
        start(client, step, folder, opt={'cull': 1.0, 'dedup': 0.8}[step])
    return start(client, 'rank', folder, **options)


def god_mode(client, folder, **options):
    """All steps like God Mode runs them. Finish only looks for crops if they are switched on."""
    ranked = up_to_rank(client, folder, **options)
    return start(client, 'finish', folder) if options.get('suggest_crops') else ranked


def choose(client, **options):
    return client.post('/api/weights', json=options).json


def accept_crop(client, folder, name, kind='same', status=200):
    response = client.post('/api/crop', json={'path': str(folder / name), 'kind': kind})
    assert response.status_code == status
    return response.json


def wait_for_export(client):
    for _ in range(2000):
        progress = client.get('/api/progress/export').json
        if not progress['running'] and progress.get('result'):
            return progress['result']
        time.sleep(0.01)
    pytest.fail('the export did not finish')


def image(client, url):
    response = client.get(url)
    assert response.status_code == 200 and response.mimetype == 'image/jpeg'
    return Image.open(io.BytesIO(response.data))


def restart():
    photo_curator.state['rank'].update(scores=[], left_out=[], photos={}, crops={},
                                       search=photo_curator._no_search())
    store._checked.clear()


def names(answer):
    return [p['name'] for p in answer['photos']]


def photo(answer, name):
    (found,) = [p for p in answer['photos'] if p['name'] == name]
    return found


def crop_marks(answer):
    """{name: whether it is cropped} of the photos with any crop."""
    return {p['name']: p['cropped'] for p in answer['photos'] if 'crops' in p}


def brighter_marks(answer):
    """{name: whether it is brightened} of the photos with a brighter version."""
    return {p['name']: p['brighter']['accepted'] for p in answer['photos'] if 'brighter' in p}
