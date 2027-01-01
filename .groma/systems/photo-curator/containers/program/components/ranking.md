---
type: C4 Component
title: Photo scoring
status: stable
groma:
  id: ranking
  parent: program
  code:
    - scanner: python
      file: curator/ranking.py
  technology: OpenCV, NumPy
description: Scores composition, technique, sharpness, colour and aesthetics
---

Calculates the sub-scores of a photo from 0 to 100 with fixed formulas and without a model. How they are weighed into one score is in Selection rules, so new weights need no new measurement.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [curator/ranking.py](../../../../../../curator/ranking.py) | [curator/images.py](../../../../../../curator/images.py) | Decodes photos | Python call |
