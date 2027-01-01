---
type: C4 Component
title: Photo export
status: stable
groma:
  id: export
  parent: program
  code:
    - scanner: python
      file: curator/export.py
  technology: Pillow, LittleCMS
description: Writes the selected photos to a new folder outside the photo folder
---

A profile says what to make: a JPEG that is ready to share, upright, in sRGB and without metadata, or an exact copy of the original. Accepted crops and brighter versions only apply to the JPEGs. All names are decided before the first file is written, and a file gets its final name only after it was checked. A photo that fails does not stop the others.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [curator/export.py](../../../../../../curator/export.py) | [curator/images.py](../../../../../../curator/images.py) | Decodes photos | Python call |
| [curator/export.py](../../../../../../curator/export.py) | [curator/crops.py](../../../../../../curator/crops.py) | Converts crops to pixels | Python call |
| [curator/export.py](../../../../../../curator/export.py) | [curator/brighter.py](../../../../../../curator/brighter.py) | Brightens accepted photos | Python call |
| [curator/export.py](../../../../../../curator/export.py) | [curator/workers.py](../../../../../../curator/workers.py) | Converts in parallel | Python call |
| [curator/export.py](../../../../../../curator/export.py) | [curator/paths.py](../../../../../../curator/paths.py) | Protects the photo folder | Python call |
| [Photo export](export.md "export") | [Operating system](../../../../../externals/operating-system.md "operating-system") | Writes exported photos | File system |
