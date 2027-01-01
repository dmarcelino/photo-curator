---
type: C4 Component
title: Brighter versions
status: stable
groma:
  id: brighter
  parent: program
  code:
    - scanner: python
      file: curator/brighter.py
  technology: OpenCV, NumPy
description: Suggests and calculates brighter versions of photos with dark faces
---

Compares how light the main faces are with the rest of the photo to decide whether to suggest anything. The correction then brightens the dark parts of the whole photo, not only the faces. Previews and exports use the same correction.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [curator/brighter.py](../../../../../../curator/brighter.py) | [curator/crops.py](../../../../../../curator/crops.py) | Finds the main faces | Python call |
