---
type: C4 Component
title: Measurement
status: stable
groma:
  id: measure
  parent: program
  code:
    - scanner: python
      file: curator/measure.py
    - scanner: python
      file: curator/sharpness.py
  technology: OpenCV, NumPy
description: Measures a photo, or reuses what was measured before
---

Every measurement is a named step with a version. Saved values of the current version are used, and new ones are saved at once, so a stopped run continues where it was. A photo that changes meanwhile is refused instead of saved.

It includes the sharpness formulas. Cull and Dedup measure sharpness differently on purpose: Cull takes the sharpest parts of a photo, Dedup the whole frame. Measurements that need a model come with their own function, from Face models or Body model.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [curator/measure.py](../../../../../../curator/measure.py) | [curator/store.py](../../../../../../curator/store.py) | Reuses and saves measurements | Python call |
| [curator/measure.py](../../../../../../curator/measure.py) | [curator/images.py](../../../../../../curator/images.py) | Decodes photos | Python call |
| [curator/measure.py](../../../../../../curator/measure.py) | [curator/dedup.py](../../../../../../curator/dedup.py) | Calculates signatures | Python call |
| [curator/measure.py](../../../../../../curator/measure.py) | [curator/ranking.py](../../../../../../curator/ranking.py) | Scores photos | Python call |
