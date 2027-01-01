"""A fake for an open RAW file."""

import io

import numpy as np

from curator import images

ORANGE = (230, 120, 20)


class FakeRaw:
    """An open 24-megapixel RAW file with the given preview."""
    def __init__(self, preview, flip=0, exif=None, sensor=(6016, 4016)):
        self.sizes = type('Sizes', (), {'width': sensor[0], 'height': sensor[1], 'flip': flip})
        self.preview, self.exif = preview, exif

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def extract_thumb(self):
        if self.preview is None:
            raise images.rawpy.LibRawNoThumbnailError(b'no thumbnail')
        jpeg = io.BytesIO()
        self.preview.save(jpeg, 'JPEG', quality=95, **({'exif': self.exif} if self.exif else {}))
        return type('Thumb', (), {'format': images.rawpy.ThumbFormat.JPEG,
                                  'data': jpeg.getvalue()})

    def postprocess(self, **options):
        assert not options.get('half_size')
        shape = (self.sizes.height, self.sizes.width)
        if self.sizes.flip & 4:
            shape = shape[::-1]
        return np.full((*shape, 3), ORANGE, dtype=np.uint8)
