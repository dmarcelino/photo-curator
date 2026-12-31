"""When photos were taken, the sessions they belong to, and ranges of dates."""

import logging
import os
import time

import pytest
from helpers import RAW_SAMPLE, raw_photo, save, scene, the_entry
from PIL import Image

from curator import dates, images
from curator.dates import Session, is_in, limit, sessions
from curator.folders import list_images
from curator.store import Photo
from curator.workers import Stopped

LUNCH, NOON = '2024:06:01 12:04:09', '2024-06-01T12:04:09'
RAW_DATE = b'2023:11:18 09:49:12'         # in the sample: twice for the camera, then in its preview


def photos_in(folder):
    return [Photo(p, p.stat().st_size, p.stat().st_mtime_ns) for p in list_images(folder)]


def read(folder, watch=lambda *progress: None, **options):
    return dates.read(photos_in(folder), watch, **options)


@pytest.fixture
def opened(monkeypatch):
    """The names of the photos that are opened to read their date."""
    names, function = [], dates._read

    def counting(path):
        names.append(path.name)
        return function(path)
    monkeypatch.setattr(dates, '_read', counting)
    return names


# ------------------------------------------------------------------------ one photo

@pytest.mark.parametrize('ext', ['jpg', 'heic', 'tif', 'png', 'webp'])
def test_every_format_has_its_date(tmp_path, ext):
    save(tmp_path / f'photo.{ext}', scene(1, (200, 150)), taken=LUNCH)
    save(tmp_path / f'without.{ext}', scene(1, (200, 150)))
    assert read(tmp_path) == {f'photo.{ext}': NOON, f'without.{ext}': None}


def test_only_the_date_of_the_camera_counts(tmp_path):
    exif = Image.Exif()
    exif[0x0132] = '2024:07:01 09:00:00'                  # DateTime: when it was edited
    save(tmp_path / 'edited.jpg', scene(1), exif=exif)
    assert read(tmp_path) == {'edited.jpg': None}


@pytest.mark.parametrize('date', [
    '0000:00:00 00:00:00', '    :  :     :  :  ', '2024:13:01 12:00:00', '2024:02:30 12:00:00',
    '2024:06:01 25:00:00', '2024:06:01', 'yesterday'])
def test_what_is_not_a_date_counts_as_none(tmp_path, date):
    save(tmp_path / 'a.jpg', scene(1), taken=date)
    assert read(tmp_path) == {'a.jpg': None}


def test_a_damaged_photo_does_not_keep_the_others_from_being_read(tmp_path):
    save(tmp_path / 'a.jpg', scene(1), taken=LUNCH)
    for name in ('broken.jpg', 'broken.rw2', 'broken.heic', 'broken.tif'):
        (tmp_path / name).write_bytes(b'not a photo')
    (tmp_path / 'empty.png').touch()
    taken = read(tmp_path)
    assert taken.pop('a.jpg') == NOON
    assert len(taken) == 5 and set(taken.values()) == {None}


def test_the_log_says_where_reading_a_date_failed(tmp_path, monkeypatch, caplog):
    """Only in detail, because a photo without a date is nothing special."""
    def defect(path):
        return {}['no such key']
    save(tmp_path / 'a.jpg', scene(1), taken=LUNCH)
    monkeypatch.setattr(dates, '_read', defect)
    with caplog.at_level(logging.DEBUG, 'curator.dates'):
        assert read(tmp_path) == {'a.jpg': None}
    entry = the_entry(caplog, 'curator.dates')
    assert entry.levelname == 'DEBUG' and entry.exc_info[0] is KeyError
    assert entry.getMessage() == f"no date in {tmp_path / 'a.jpg'}: 'no such key'"


def test_a_photo_out_of_reach_is_tried_again(tmp_path):
    """For example, because its memory card was taken out for a moment."""
    path = save(tmp_path / 'a.jpg', scene(1), taken=LUNCH)
    photos = photos_in(tmp_path)
    path.rename(tmp_path / 'away')
    assert dates.read(photos, lambda *progress: None) == {'a.jpg': None}
    (tmp_path / 'away').rename(path)
    assert dates.read(photos, lambda *progress: None) == {'a.jpg': NOON}


@pytest.mark.skipif(os.name == 'nt' or not hasattr(os, 'geteuid') or os.geteuid() == 0,
                    reason='needs a file that this user may not read')
@pytest.mark.parametrize('name', ['a.jpg', 'a.rw2'])
def test_a_photo_that_cannot_be_opened_is_not_one_without_a_date(tmp_path, name):
    """LibRaw's own errors don't say why, so a RAW file needs the same care."""
    path = tmp_path / name
    raw_photo(path) if name.endswith('.rw2') else save(path, scene(1), taken=LUNCH)
    problems = {}
    path.chmod(0)
    try:
        assert read(tmp_path, problems=problems) == {name: None}
    finally:
        path.chmod(0o600)
    assert isinstance(problems.pop(name), PermissionError)
    assert read(tmp_path, problems=problems)[name] and not problems


def test_a_damaged_photo_is_one_without_a_date(tmp_path):
    problems = {}
    for name in ('broken.jpg', 'broken.rw2'):
        (tmp_path / name).write_bytes(b'not a photo')
    assert read(tmp_path, problems=problems) == {'broken.jpg': None, 'broken.rw2': None}
    assert not problems


def test_a_tiff_file_is_not_read_completely(tmp_path, monkeypatch):
    save(tmp_path / 'a.tif', scene(1), taken=LUNCH)
    monkeypatch.setattr(images, 'open_image_pil', None)
    monkeypatch.setattr(Image.Image, 'load', None)
    assert read(tmp_path) == {'a.tif': NOON}


# ------------------------------------------------------------------------------ RAW

@pytest.fixture
def never_developed(monkeypatch):
    """Fails if more is asked of a RAW file than its preview and what LibRaw found."""
    function = images.rawpy.imread

    class OnlyThese:
        def __init__(self, path):
            self.raw = function(path)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            self.raw.close()

        def __getattr__(self, name):
            assert name in ('extract_thumb', 'other')
            return getattr(self.raw, name)
    monkeypatch.setattr(images.rawpy, 'imread', OnlyThese)


def raw_with_dates(path, *found):
    """The sample with other dates, in the order of RAW_DATE."""
    parts = RAW_SAMPLE.read_bytes().split(RAW_DATE)
    assert len(parts) == 6
    data = b''.join(part + date for part, date in zip(parts, (*found, b'')))
    path.write_bytes(data)


NONE, CAMERA, PREVIEW = b'0000:00:00 00:00:00', b'2024:06:01 12:04:09', b'2024:06:01 19:00:00'


@pytest.mark.parametrize('found, expected', [
    ([CAMERA] * 2 + [PREVIEW] * 3, '2024-06-01T19:00:00'), ([CAMERA] * 2 + [NONE] * 3, NOON),
    ([NONE] * 5, None)])
def test_a_raw_file(tmp_path, never_developed, found, expected):
    raw_with_dates(tmp_path / 'a.rw2', *found)
    if expected == NOON and not hasattr(images.rawpy.RawPy, 'other'):
        pytest.skip('this version of rawpy does not say when a photo was taken')
    assert read(tmp_path) == {'a.rw2': expected}


def test_a_raw_file_without_a_preview(tmp_path, never_developed, monkeypatch):
    raw_photo(tmp_path / 'a.rw2')
    monkeypatch.setattr(dates, 'exif_date', lambda img: None)
    expected = '2023-11-18T09:49:12' if hasattr(images.rawpy.RawPy, 'other') else None
    assert read(tmp_path) == {'a.rw2': expected}


@pytest.mark.skipif(not hasattr(time, 'tzset'), reason='Windows can only change it for all programs')
@pytest.mark.parametrize('zone', ['UTC', 'Asia/Tokyo', 'America/Los_Angeles'])
def test_the_time_zone_of_the_computer_does_not_matter(tmp_path, monkeypatch, zone):
    monkeypatch.setenv('TZ', zone)
    time.tzset()
    try:
        # A time that doesn't exist in Los Angeles, because the clocks go forward.
        save(tmp_path / 'a.jpg', scene(1), taken='2024:03:10 02:30:00')
        raw_with_dates(tmp_path / 'b.rw2', *[CAMERA] * 2, *[NONE] * 3)
        raw_with_dates(tmp_path / 'c.rw2', *[NONE] * 5)
        expected = NOON if hasattr(images.rawpy.RawPy, 'other') else None
        assert read(tmp_path) == {'a.jpg': '2024-03-10T02:30:00', 'b.rw2': expected, 'c.rw2': None}
    finally:
        monkeypatch.undo()
        time.tzset()


# ---------------------------------------------------------------------- many photos

def test_no_photo_is_read_twice(tmp_path, opened):
    for name, taken in (('a.jpg', LUNCH), ('b.jpg', None)):
        save(tmp_path / name, scene(1), taken=taken)
    (tmp_path / 'broken.jpg').write_bytes(b'not a photo')
    first = read(tmp_path)
    assert sorted(opened) == ['a.jpg', 'b.jpg', 'broken.jpg']
    opened.clear()
    assert read(tmp_path) == first and opened == []


def test_only_a_changed_photo_is_read_again(tmp_path, opened):
    for name in ('a.jpg', 'b.jpg'):
        save(tmp_path / name, scene(1), taken=LUNCH)
    read(tmp_path)
    opened.clear()
    save(tmp_path / 'b.jpg', scene(1), taken='2024:06:02 08:00:00')
    os.utime(tmp_path / 'b.jpg', ns=(1, 1))               # also if the clock is not precise
    assert read(tmp_path) == {'a.jpg': NOON, 'b.jpg': '2024-06-02T08:00:00'}
    assert opened == ['b.jpg']


def test_reading_can_be_stopped(tmp_path, opened):
    for i in range(6):
        save(tmp_path / f'{i}.jpg', scene(1, (80, 60)), taken=LUNCH)
    seen = []

    def watch(done, total, photo):
        seen.append((done, total, photo.name))
        if done == 2:
            raise Stopped
    with pytest.raises(Stopped):
        read(tmp_path, watch, at_once=1)
    assert seen == [(0, 6, '0.jpg'), (1, 6, '1.jpg'), (2, 6, '2.jpg')]
    assert opened == ['0.jpg', '1.jpg']


# ------------------------------------------------------------------------- sessions

@pytest.mark.parametrize('times, expected', [
    ([], []),
    # Lunch and dinner, in any order.
    (['2024-06-01T19:02:00', '2024-06-01T12:04:00', '2024-06-01T21:00:00', '2024-06-01T22:47:58',
      '2024-06-01T13:30:00', '2024-06-01T15:10:00'],
     [Session('2024-06-01T12:04:00', '2024-06-01T15:10:00', 3),
      Session('2024-06-01T19:02:00', '2024-06-01T22:47:58', 3)]),
    # A party past midnight.
    (['2024-12-31T20:00:00', '2024-12-31T22:00:00', '2024-12-31T23:59:59', '2025-01-01T01:30:00'],
     [Session('2024-12-31T20:00:00', '2025-01-01T01:30:00', 4)]),
    (['2024-06-01T12:00:00', '2024-06-01T14:00:00'],
     [Session('2024-06-01T12:00:00', '2024-06-01T14:00:00', 2)]),
    (['2024-06-01T12:00:00', '2024-06-01T14:00:01'],
     [Session('2024-06-01T12:00:00', '2024-06-01T12:00:00', 1),
      Session('2024-06-01T14:00:01', '2024-06-01T14:00:01', 1)])])
def test_sessions(times, expected):
    assert sessions(times) == expected


# --------------------------------------------------------------------------- ranges

@pytest.mark.parametrize('text, start, end', [
    ('2024-06-01', '2024-06-01T00:00', '2024-06-01T23:59'),
    ('2024-06-01 18:30', '2024-06-01T18:30', '2024-06-01T18:30'),
    ('2024-06-01T18:30', '2024-06-01T18:30', '2024-06-01T18:30')])
def test_the_limits_of_a_range(text, start, end):
    assert (limit(text), limit(text, end=True)) == (start, end)


@pytest.mark.parametrize('text', ['', '2026-13-40', '2024-02-30', '2024-06-01 24:00', '01.06.2024',
                                  '2024-06-01 18', '2024-06-01T18:30:20', '2024-06-01T18:30Z', '٢٠٢٤-06-01'])
def test_what_is_not_a_limit(text):
    with pytest.raises(ValueError):
        limit(text)


@pytest.mark.parametrize('taken, start, end, expected', [
    ('2024-06-01T22:47:58', None, '2024-06-01T22:47', True),
    ('2024-06-01T22:48:00', None, '2024-06-01T22:47', False),
    ('2024-06-01T19:02:00', '2024-06-01T19:02', None, True),
    ('2024-06-01T19:01:59', '2024-06-01T19:02', None, False),
    ('2024-06-01T20:00:00', '2024-06-01T19:02', '2024-06-01T22:47', True),
    (None, '2024-06-01T19:02', None, False), (None, None, '2024-06-01T22:47', False),
    (None, None, None, True)])
def test_what_is_in_a_range(taken, start, end, expected):
    assert is_in(taken, start, end) == expected
