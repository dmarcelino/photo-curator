"""The standard result: tiers, groups and TOP N of one folder, as recorded
before measuring and deciding were separated (commit 9557a2f).

A failure here means that users get another selection than before. Change the
recorded values only if that is the purpose of a change."""

import pytest
from helpers import blurred, raw_photo, save, scene

from curator.pipeline import Settings, run
from curator.store import open_store


def reframed(seed, shift):
    """The scene as shot again with the camera moved a little."""
    return scene(seed, (1000, 700)).crop((shift, shift // 2, 800 + shift, 600 + shift // 2))


@pytest.fixture(scope='module')
def recorded_folder(tmp_path_factory):
    folder = tmp_path_factory.mktemp('recorded')
    for i in (1, 2, 3, 5):
        save(folder / f'sharp{i}.jpg', scene(i))
    save(folder / 'soft1.jpg', blurred(scene(11), 1))
    save(folder / 'soft2.jpg', blurred(scene(12), 1.2))
    save(folder / 'blurry1.jpg', blurred(scene(21)))
    save(folder / 'blurry2.jpg', blurred(scene(22), 6))
    save(folder / 'blurry3.jpg', blurred(scene(1)))             # like sharp1
    # A burst, of which the second frame is the sharpest.
    for i, (shift, radius) in enumerate(((0, 1), (30, 0), (60, 0.4)), 1):
        save(folder / f'burst{i}.jpg', blurred(reframed(31, shift), radius),
             taken=f'2024:06:01 12:00:0{i}')
    save(folder / 'similar2.png', blurred(scene(2), 0.4))
    save(folder / 'phone1.heic', scene(41))
    save(folder / 'phone2.heic', blurred(scene(42)))
    raw_photo(folder / 'camera.rw2')
    return folder


TIERS = {
    'sharp': {'burst2.jpg', 'burst3.jpg', 'camera.rw2', 'phone1.heic', 'sharp1.jpg', 'sharp2.jpg',
              'sharp3.jpg', 'sharp5.jpg', 'similar2.png'},
    'soft': {'burst1.jpg', 'soft1.jpg', 'soft2.jpg'},
    'blurry': {'blurry1.jpg', 'blurry2.jpg', 'blurry3.jpg', 'phone2.heic'},
}
# (best photo, number of photos), in the order in which the groups were found.
GROUPS = [('burst2.jpg', 3), ('camera.rw2', 1), ('phone1.heic', 1), ('sharp1.jpg', 1),
          ('sharp2.jpg', 2), ('sharp3.jpg', 1), ('sharp5.jpg', 1), ('soft1.jpg', 1),
          ('soft2.jpg', 1)]
# Best first. The scores may differ a little between systems.
TOP = [('sharp3.jpg', 69.0), ('burst2.jpg', 66.6), ('sharp1.jpg', 66.0), ('camera.rw2', 64.5),
       ('soft2.jpg', 59.0), ('phone1.heic', 58.6), ('sharp5.jpg', 58.2), ('sharp2.jpg', 57.3),
       ('soft1.jpg', 55.7)]


def test_the_standard_result(recorded_folder, cull, dedup, rank, client, app):
    tiers = cull(recorded_folder, rescue=True)
    assert {tier: {n for n, t in tiers.items() if t == tier} for tier in TIERS} == TIERS

    best = dedup(recorded_folder)
    sizes = {p['name']: p['group'] for p in app.state['dedup']['photos']}
    assert [(name, sizes[name]) for name in best] == GROUPS

    rank(recorded_folder)
    top = client.get('/api/progress/rank').json['photos']
    assert [p['name'] for p in top] == [name for name, _ in TOP]
    assert [float(p['score']) for p in top] == pytest.approx([s for _, s in TOP], abs=0.2)


def test_the_steps_without_the_page_give_the_same(recorded_folder):
    with open_store() as store:
        result = run(store, str(recorded_folder), Settings(), lambda *progress: None)
    assert {tier: {n for n, t in result.tiers.items() if t == tier} for tier in TIERS} == TIERS
    assert [d.name for d in result.selected()] == [name for name, _ in TOP]

    can_be_selected = TIERS['sharp'] | TIERS['soft']
    groups = {}
    for name, best in result.groups.items():
        if name in can_be_selected:
            groups.setdefault(best, set()).add(name)
    assert [(best, len(names)) for best, names in groups.items()] == GROUPS
    assert groups['burst2.jpg'] == {'burst1.jpg', 'burst2.jpg', 'burst3.jpg'}
    assert groups['sharp2.jpg'] == {'sharp2.jpg', 'similar2.png'}
    assert result.groups['blurry3.jpg'] == 'sharp1.jpg'
