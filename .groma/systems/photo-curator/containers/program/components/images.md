---
type: C4 Component
title: Photo decoding
status: stable
groma:
  id: images
  parent: program
  code:
    - scanner: python
      file: curator/images.py
  technology: OpenCV, Pillow, rawpy, pillow-heif
description: Opens JPEG, PNG, RAW and HEIC photos for all other parts
---

For RAW files it takes the preview that the camera embedded, which is much faster, and develops the RAW data only if there is no usable one or an export needs more detail. Without the optional libraries for RAW and HEIC, other photos still work.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [Photo decoding](images.md "images") | [Operating system](../../../../../externals/operating-system.md "operating-system") | Reads photos | File system, read only |
