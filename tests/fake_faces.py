"""Prepared faces, and a model that finds them. The repository has no photos of
people, so the tests say which faces a photo has."""

import dataclasses
import threading
import zlib

import cv2
import numpy as np
from helpers import save, scene
from PIL import Image, ImageDraw, ImageFilter

from curator import bodies
from curator.faces import Entry, Face

# How `face_photo` marks who is where: the colours (BGR) of its squares.
PEOPLE = {'red': (0, 0, 255), 'green': (0, 255, 0), 'blue': (255, 0, 0),
          'yellow': (0, 255, 255), 'pink': (255, 0, 255)}
# The same for people whose faces are dark: a lightness of about 10 and 21 of 100.
IN_THE_DARK = {'shadow': (25, 15, 60), 'dusk': (40, 40, 80)}


def unit(vector):
    vector = np.asarray(vector, np.float32)
    return vector / np.linalg.norm(vector)


def a_face(who, box=(0.1, 0.1, 0.2, 0.2), pixels=100, length=128):
    """A face with a vector that always is the same for the same `who`."""
    rng = np.random.default_rng(zlib.crc32(str(who).encode()))
    return Face(box=box, landmarks=(0.15,) * 10, pixels=pixels, confidence=0.95,
                vector=unit(rng.normal(size=length)))


def face_photo(path, *people, seed=1, size=(400, 300), start=20, blurred=(), **options):
    """A photo with a square of 60 pixels for each person, the first `start` pixels from the
    left edge. It has fine lines, so that it counts as sharp, except for those who are
    `blurred`."""
    img = scene(seed, size).convert('L').convert('RGB')       # no other colours
    draw = ImageDraw.Draw(img)
    for i, who in enumerate(people):
        left = start + 90 * i
        colour = (PEOPLE.get(who) or IN_THE_DARK[who])[::-1]
        draw.rectangle((left, 100, left + 59, 159), fill=colour)
        for x in range(left, left + 60, 4) if who in PEOPLE and who not in blurred else ():
            draw.rectangle((x, 100, x + 1, 159), fill=tuple(abs(c - 24) for c in colour))
    return save(path, img, **options)


class ColourModel:
    """Takes every square in one of the colours for the face of that person."""

    def __init__(self):
        self.calls = 0
        self._lock = threading.Lock()

    def __call__(self, bgr):
        with self._lock:
            self.calls += 1
        height, width = bgr.shape[:2]
        found = []
        for who, colour in {**PEOPLE, **IN_THE_DARK}.items():
            near = 60 if who in PEOPLE else 4
            mask = cv2.inRange(bgr, *(np.clip(np.array(colour) + d, 0, 255)
                                      for d in (-near, near)))
            _, _, boxes, _ = cv2.connectedComponentsWithStats(mask)
            for x, y, w, h, area in sorted(boxes[1:].tolist()):
                if area > 0.8 * w * h and min(w, h) >= 8:
                    found.append(a_face(who, (x / width, y / height, w / width, h / height),
                                        min(w, h)))
        return found


def entry(model=None, **changes):
    """An entry that needs no files, so it always is installed."""
    model = model or ColourModel()
    return dataclasses.replace(Entry(
        id='colours', version=1, files=(), load=lambda contents: model, alike=0.4,
        alike_range=(0.3, 0.6), smallest=40), **changes)


def finder_entry(model=None, **changes):
    """The same, for a model that doesn't describe the faces that it finds."""
    model = model or ColourModel()
    return entry(**{'load': lambda contents: lambda bgr: [
        dataclasses.replace(face, vector=None) for face in model(bgr)],
        'alike': None, 'alike_range': None, **changes})


def drawn_face(size):
    """A drawing that YuNet takes for a face. About 65% of its width is the face."""
    k = size / 200
    img = Image.new('RGB', (size, size * 5 // 4), (120, 150, 170))
    draw = ImageDraw.Draw(img)

    def ellipse(x, y, width, height, colour):
        draw.ellipse([(x - width) * k, (y - height) * k, (x + width) * k, (y + height) * k],
                     fill=colour)
    skin, dark = (224, 172, 140), (60, 40, 30)
    ellipse(100, 105, 82, 100, dark)                  # hair
    ellipse(100, 125, 68, 88, skin)
    for x in (72, 128):
        draw.rectangle([(x - 17) * k, 90 * k, (x + 17) * k, 95 * k], fill=dark)
        ellipse(x, 110, 14, 8, (250, 250, 250))
        ellipse(x, 110, 7, 8, dark)
    draw.polygon([(100 * k, 112 * k), (88 * k, 148 * k), (112 * k, 148 * k)], fill=(190, 146, 119))
    ellipse(100, 174, 26, 9, (170, 60, 60))
    return img.filter(ImageFilter.GaussianBlur(size / 70))


def dark_photo(path, *people, seed=1, size=(400, 300), start=20, **options):
    """A photo with a light background, so that people IN_THE_DARK get a suggestion for a
    brighter version."""
    face_photo(path, *people, seed=seed, size=size, start=start)
    img = np.asarray(Image.open(path)).copy()
    grey = (img == img[:, :, :1]).all(axis=2)
    img[grey] = 110 + img[grey] // 2
    return save(path, Image.fromarray(img), **options)


def distant_photo(path, *people, size=(1200, 900), start=500, **options):
    """A photo in which the faces are so small that it can get a suggestion for a crop. For
    that, tests also need the fixture `small_crops`."""
    return face_photo(path, *people, size=size, start=start, **options)


class BodyModel:
    """Finds a body below every face that `ColourModel` finds, or else the given `boxes`."""

    def __init__(self, boxes=None):
        self.boxes, self.calls = boxes, 0
        self._lock = threading.Lock()

    def __call__(self, bgr):
        with self._lock:
            self.calls += 1
        if self.boxes is not None:
            return self.boxes
        return [body_below(face) for face in ColourModel()(bgr)]


def distant_photos(folder):
    """Two photos of people far away, one of someone near, and one without anybody."""
    distant_photo(folder / 'far1.png', 'red', seed=1)
    distant_photo(folder / 'far2.png', 'red', 'green', seed=2)
    distant_photo(folder / 'near.png', 'blue', seed=3, size=(700, 300), start=300)
    save(folder / 'view.png', scene(10, (400, 300)).convert('L'))
    return folder


def body_below(face):
    left, top, width, height = face.box
    return (max(0, left - width / 2), top, min(2 * width, 1), min(6 * height, 1 - top))


def body_entry(model=None, **changes):
    """An entry that needs no files."""
    model = model or BodyModel()
    return dataclasses.replace(bodies.Entry(
        id='colours', version=1, files=(), load=lambda contents: model), **changes)
