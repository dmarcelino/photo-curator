#!/usr/bin/env python3
"""Time reading when photos were taken, Cull, Dedup, Rank, People, People Coverage, the searches
in Finish for the TOP 50 and an export on 250 generated 12-megapixel photos, a third of them
blurry or similar to another.
Not a test: pytest doesn't collect it.

    python tests/benchmark.py <folder for the photos> [--app <folder of the app>]

Generates the photos the first time. With --app, another version of the app can
be timed on the same photos. Its data goes to a new temporary folder; pass
--data <folder> twice in a row to time a second run. People uses the models in
--models <folder>. The photos have no faces, so telling faces apart isn't timed. For
People Coverage, which is Rank with its extra work, each photo gets two prepared faces
in addition to looking for real ones. For crops, which Finish looks for, each photo gets a
prepared person who is far away, so bodies are looked for in all of them. How light that
person's face is gets measured in all of them, too. In real folders, that is a small part.
The export of the TOP 50 is timed without and with a brighter version of each photo.
Dates are also read from 20 of the photos as HEIC. All files were just written or read, so the
computer has them in memory: a memory card is slower.
"""

import argparse
import dataclasses
import logging
import os
import sys
import tempfile
import threading
import time
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
COUNT, SIZE, HEIC_COUNT = 250, (4000, 3000), 20


def make_photo(job):
    folder, i = job
    sys.path.insert(0, str(HERE))
    from helpers import add_details, blurred, save, scene
    from PIL import Image
    kind = i % 6            # 4 and 5: a blurry photo, and one like the photo before
    seed = i - 5 if kind == 5 else i
    img = scene(seed, (1000, 750))
    if kind == 5:
        img = img.crop((8, 6, 1000, 750))
    if kind == 4:
        img = blurred(img, 8)
    img = img.resize(SIZE, Image.Resampling.BICUBIC)
    if kind != 4:
        img = add_details(img, seed + 1000, count=300, largest=200)
    # Minutes apart, so that no two count as a burst.
    save(folder / f'{i:03d}.jpg', img, taken=f'2024:06:01 {i // 60:02d}:{i % 60:02d}:00')


def make_heic(job):
    folder, i = job
    sys.path.insert(0, str(HERE))
    from helpers import save
    from PIL import Image
    with Image.open(folder / f'{i:03d}.jpg') as img:
        save(folder / 'heic' / f'{i:03d}.heic', img, exif=img.getexif())


def time_dates(folder):
    """Without the page, which would remember the dates."""
    try:
        from curator import dates
    except ImportError:              # an earlier version of the app
        return
    from curator.folders import list_images
    from curator.store import Photo
    for kind, photos in (('JPEG', list_images(folder)), ('HEIC', list_images(folder / 'heic'))):
        photos = [Photo(p, p.stat().st_size, p.stat().st_mtime_ns) for p in photos]
        for again in ('', ' again'):
            start = time.perf_counter()
            taken = dates.read(photos, lambda *progress: None)
            took = time.perf_counter() - start
            print(f'Reading the dates of {len(photos)} {kind} files{again}: {took * 1000:.1f} ms, '
                  f'{took / len(photos) * 1000:.2f} ms each, '
                  f'{sum(map(bool, taken.values()))} have one')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('photos', type=Path)
    parser.add_argument('--app', type=Path, default=HERE.parent)
    parser.add_argument('--data', default=None)
    parser.add_argument('--models', type=Path)
    args = parser.parse_args()

    args.photos.mkdir(parents=True, exist_ok=True)
    jobs = [(args.photos, i) for i in range(COUNT) if not (args.photos / f'{i:03d}.jpg').exists()]
    heic = [(args.photos, i) for i in range(HEIC_COUNT)
            if not (args.photos / 'heic' / f'{i:03d}.heic').exists()]
    if jobs or heic:
        with ProcessPoolExecutor(max_workers=max(1, (os.cpu_count() or 2) // 2)) as pool:
            list(pool.map(make_photo, jobs))
            list(pool.map(make_heic, heic))

    os.environ['PHOTOCURATOR_DATA'] = args.data or tempfile.mkdtemp()
    sys.path.insert(0, str(args.app.resolve()))
    try:
        from web import app, session, steps
    except ImportError:              # an earlier version of the app
        import photo_curator as app
        session = steps = app
    logging.disable(logging.INFO)
    cache = Path(tempfile.mkdtemp())
    app.THUMB_DIR = cache            # earlier versions keep signatures there
    try:
        import curator.paths
        curator.paths.cache_folder = lambda: cache
    except ImportError:              # an earlier version of the app
        pass
    folder, times = str(args.photos.resolve()), {}
    time_dates(args.photos)

    def timed(step, *how, **options):
        start = time.perf_counter()
        if hasattr(steps, 'claim'):      # earlier versions do this in the function of the step
            steps.claim(step, folder)
            # Its entry remembers its settings, in earlier versions only their dates.
            steps.empty(step, folder, *([app.state['settings']] if 'settings' in app.state[step]
                                        else []))
        if step != 'finish':
            how = (folder, *how)
        getattr(steps, f'run_{step}')(*how, **options)
        times[step] = time.perf_counter() - start
        print(f'{step:<6}{times[step]:6.1f} s   {app.state[step]["status"]}', flush=True)

    def chosen(*before, **changes):
        """The settings for a step, with these changes from now on. An earlier version of the app
        gets each value `before` on its own, and keeps the settings in separate keys."""
        if 'settings' not in app.state:
            app.state.update(changes)
            return before
        app.state['settings'] = dataclasses.replace(app.state['settings'], **changes)
        return (app.state['settings'],)

    timed('cull', *chosen(1.0, True, True))
    timed('dedup', *chosen(0.8))

    # The TOP N is final once every photo that can be selected has a score.
    final, start = [], time.perf_counter()

    def wait_for_top():
        rank = app.state['rank']
        while not final:
            if rank['total'] and len(rank['scores']) == rank['total']:
                final.append(time.perf_counter() - start)
            time.sleep(0.005)
    app.state['rank'].update(total=0, scores=[])
    waiting = threading.Thread(target=wait_for_top, daemon=True)
    waiting.start()
    timed('rank', *chosen())
    waiting.join(timeout=5)
    print(f'TOP N final after {times["cull"] + times["dedup"] + final[0]:.1f} s, '
          f'everything done after {sum(times.values()):.1f} s')

    if args.models:
        from curator import faces, images, models
        entry, read, decoded = faces.CURRENT, images.imread_bgr, []
        model = entry.load({f.name: ((models.INCLUDED if f.included else args.models)
                                     / f.name).read_bytes() for f in entry.files})
        images.imread_bgr = lambda path, **how: decoded.append(path) or read(path, **how)
        timed('people', *chosen(), entry, model)
        print(f'People decoded {len(decoded)} photos')

        sys.path.insert(0, str(HERE))
        from fake_faces import a_face
        def with_prepared(bgr):
            i = zlib.crc32(bgr[::50, ::50].tobytes())       # whatever photo comes first
            return model(bgr) + [a_face(f'{i % 30}', (0.1, 0.1, 0.2, 0.3), 800),
                                 a_face(f'{i * 7 % 50} too', (0.5, 0.5, 0.1, 0.15), 400)]
        # An entry of its own, so that nothing of People is reused.
        entry_of_faces = entry
        faces.CURRENT = dataclasses.replace(entry, id='benchmark')
        decoded.clear()
        timed('rank', *chosen('all', 'both', people_coverage=True), with_prepared)
        start = time.perf_counter()
        covered = session.ranking()['coverage']
        print(f'People Coverage decoded {len(decoded)} times. Selecting took '
              f'{time.perf_counter() - start:.3f} s, and covers {covered["covered"]} of '
              f'{covered["people"]} people')

        from curator import bodies
        finder, find = models.load(faces.FINDER), models.load(bodies.CURRENT)

        def with_distant(bgr):
            return finder(bgr) + [dataclasses.replace(
                a_face('someone', (0.45, 0.2, 0.04, 0.06), 180), vector=None)]

        def with_body(bgr):
            return find(bgr) + [(0.43, 0.18, 0.08, 0.5)]
        def top():
            return [p['name'] for p in session.build_topn()]
        faces.CURRENT = dataclasses.replace(entry_of_faces, id='benchmark-crops')      # reuse nothing
        # Rank has its scores already. It doesn't look for faces or bodies.
        decoded.clear()
        timed('rank', *chosen(people_coverage=False, suggest_crops=True))
        print(f'Rank with suggestions switched on decoded {len(decoded)} times')
        for _ in range(2):                 # the second time says what is reused
            decoded.clear()
            timed('finish', dict(app.state['rank']), top(), *chosen(), with_distant, with_body)
            print(f'The search for crops decoded {len(decoded)} times')
        start = time.perf_counter()
        ranked = session.ranking()['photos']
        print(f'{len(app.state["rank"]["search"]["suggested"])} photos with suggestions, '
              f'{sum("crops" in p for p in ranked)} of them in the TOP {len(ranked)}. '
              f'Selecting took {time.perf_counter() - start:.3f} s')

        read_colours = faces.upright_in_srgb
        faces.upright_in_srgb = lambda path, *how: decoded.append(path) or read_colours(path, *how)
        for _ in range(2):                 # where the faces are is known already
            decoded.clear()
            timed('finish', dict(app.state['rank']), top(),
                  *chosen(suggest_crops=False, suggest_brighter=True), with_distant,
                  **({} if 'settings' in app.state else {'look_for_brighter': True}))
            print(f'The search for brighter versions decoded {len(decoded)} times')

        from curator.brighter import Brighter
        from curator.export import PROFILES, export_photos
        from curator.pipeline import to_apply
        paths = [p['path'] for p in ranked]
        every = to_apply(app.state['rank']['photos'],
                         {p['name']: Brighter(1.0, -5.2, -0.6) for p in ranked})
        for what, versions in (('as they are', None), ('brighter', every)):
            start = time.perf_counter()
            result = export_photos(paths, folder, tempfile.mkdtemp(), PROFILES['whatsapp-hd'],
                                   brighter=versions)
            assert result.exported == len(paths) and not result.notes, result
            print(f'Exporting {len(paths)} photos {what}: {time.perf_counter() - start:.1f} s')


if __name__ == '__main__':
    main()
