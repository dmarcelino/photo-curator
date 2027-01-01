#!/usr/bin/env python3
"""Start the app safely, to try it or to check a change of the page:

    .venv/bin/python tests/demo.py

Prints the address. Stop it with Ctrl+C, or with `kill` and the process id that it prints.

It uses generated photos and prepared models that take coloured squares for faces. The photos,
the saved data, the cache, the recent folders and the exports are in a new temporary folder,
which is deleted at the end (not after `kill -9`, or when Windows ends the process). It needs no
network, and leaves the real data alone. The folder dialog is the real one, though: with it, you
can choose any folder. Not a test: pytest doesn't collect it."""

import os
import shutil
import signal
import socket
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def make_photos(folder):
    """Three sessions: sharp, blurry and similar photos, then people near and far away, then
    people in the dark."""
    from fake_faces import dark_photo, distant_photo, face_photo
    from helpers import blurred, save, scene
    from PIL import ImageEnhance
    for i in range(6):
        # Pale, or the model would take some of what is in them for faces.
        img, name = ImageEnhance.Color(scene(i)).enhance(0.4), f'IMG_{i + 1:04d}'
        save(folder / f'{name}.jpg', img, taken=f'2024:06:01 10:{i:02d}:00')
        if i % 3 == 0:                       # a second one right after it
            save(folder / f'{name}b.jpg', img.crop((8, 6, 800, 600)),
                 taken=f'2024:06:01 10:{i:02d}:01')
        if i % 3 == 1:
            save(folder / f'{name}_blurry.jpg', blurred(img), taken=f'2024:06:01 10:{i:02d}:30')

    # As PNG, because JPEG changes the colours, which tell the people apart.
    day = '2024:06:02 15'
    face_photo(folder / 'people1.png', 'red', 'green', seed=11, taken=f'{day}:00:00')
    face_photo(folder / 'people2.png', 'green', 'blue', seed=12, taken=f'{day}:05:00')
    face_photo(folder / 'people3.png', 'yellow', seed=13, taken=f'{day}:10:00')
    distant_photo(folder / 'far1.png', 'red', seed=14, taken=f'{day}:20:00')
    distant_photo(folder / 'far2.png', 'blue', 'pink', seed=15, taken=f'{day}:25:00')
    dark_photo(folder / 'dark1.png', 'shadow', seed=16, taken='2024:06:02 22:00:00')
    dark_photo(folder / 'dark2.png', 'dusk', 'shadow', seed=17, taken='2024:06:02 22:05:00')


def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def prepare(private):
    """The app with everything of its own in the folder `private`, and prepared models."""
    home, data, cache, downloads = (private / name for name in ('home', 'data', 'cache',
                                                                'Downloads'))
    for folder in (home, cache, downloads):
        folder.mkdir()
    os.environ.update(HOME=str(home), USERPROFILE=str(home), PHOTOCURATOR_DATA=str(data),
                      PHOTOCURATOR_PORT=str(free_port()))     # the app reads the port on import

    import fake_faces

    import photo_curator
    from curator import bodies, crops, export, faces, models, paths
    from web import system
    paths.cache_folder = lambda: cache
    export.downloads_folder = lambda: downloads
    system.detect_sd_cards = lambda: []      # the user's own photos
    for place in (paths.data_folder(), paths.cache_folder(), paths.recents_file(),
                  export.downloads_folder()):
        if not paths.is_inside(place, private):
            sys.exit(f'Not started: the demo would use {place}, which is not its own.')

    model = fake_faces.ColourModel()
    faces.CURRENT, faces.FINDER = fake_faces.entry(model), fake_faces.finder_entry(model)
    bodies.CURRENT = fake_faces.body_entry()
    models.is_installed = lambda entry: True
    models.load = lambda entry: entry.load({})
    crops._SMALLEST = 100                    # the photos have far fewer pixels than real ones
    return photo_curator


def main():
    for name in ('SIGTERM', 'SIGHUP'):       # else they would skip the end of this function
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: sys.exit())
    private = Path(tempfile.mkdtemp(prefix='photo-curator-demo-')).resolve()
    try:
        app = prepare(private)
        photos = private / 'photos'
        make_photos(photos)
        from web import system
        system.save_recent(str(photos))      # so that the page offers it
        print(f'\nDemo:    http://127.0.0.1:{app.PORT}\nPhotos:  {photos}\n'
              f'Stop:    Ctrl+C, or kill {os.getpid()}\n', flush=True)
        app.app.run(host='127.0.0.1', port=app.PORT, threaded=True)
    finally:
        shutil.rmtree(private, ignore_errors=True)


if __name__ == '__main__':
    main()
