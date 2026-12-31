"""Using the page the way its script does: the requests, waiting for what they start, and
reading the answers."""

import io
import re

from helpers import wait_until
from PIL import Image

import photo_curator
from curator import store


def whole_page(client):
    """The text of all that the browser loads for the page: the markup, then the styles and the
    scripts that it refers to."""
    page = client.get('/').get_data(as_text=True)
    kinds = r'(?:script|link(?=[^>]*\brel="stylesheet"))'
    files = re.findall(rf'<{kinds}\b[^>]*\b(?:href|src)="([^"]+)"', page)
    assert {file.rsplit('.')[-1] for file in files} == {'css', 'js'}, files
    texts = [page]
    for file in files:
        response = client.get(file)
        assert response.status_code == 200, file
        texts.append(response.get_data(as_text=True))
    return '\n'.join(texts)


def wait_until_done(client, step):
    """Wait for the end of something that runs in the background: a step, `dates`, `export` or
    `install`. Returns its progress."""
    progress = {}

    def is_done():
        progress.update(client.get(f'/api/progress/{step}').json)
        return not progress['running']       # true from the answer to the request that starts it
    wait_until(is_done, progress)
    return progress


def start(client, step, folder, **options):
    """Run a step like the page does, and wait for the end. Returns the progress."""
    response = client.post(f'/api/run/{step}', json={'folder': str(folder), **options})
    assert response.json == {'ok': True}
    return wait_until_done(client, step)


def up_to_rank(client, folder, **options):
    for step in ('cull', 'dedup'):
        start(client, step, folder, opt={'cull': 1.0, 'dedup': 0.8}[step])
    return start(client, 'rank', folder, **options)


def god_mode(client, folder, **options):
    """All steps like God Mode runs them: Finish only if it has something to look for."""
    ranked = up_to_rank(client, folder, **options)
    searches = options.get('suggest_crops') or options.get('suggest_brighter')
    return start(client, 'finish', folder) if searches else ranked


def choose(client, **options):
    return client.post('/api/weights', json=options).json


def accept_crop(client, folder, name, kind='same', status=200):
    response = client.post('/api/crop', json={'path': str(folder / name), 'kind': kind})
    assert response.status_code == status
    return response.json


def wait_for_export(client):
    """The result of the export that is running."""
    progress = wait_until_done(client, 'export')
    assert not progress['status'].startswith('Error'), progress
    return progress['result']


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
