---
type: C4 Component
title: Similar photos
status: stable
groma:
  id: dedup
  parent: program
  code:
    - scanner: python
      file: curator/dedup.py
  technology: Perceptual hashes and ORB, OpenCV
description: Finds out which photos show the same shot
---

Calculates a signature of each photo and compares it with the best photo of every group, so a burst is found wherever its photos are in the list. Photos taken shortly after each other need less similarity. Borderline cases are confirmed with image features, which are only then measured. The sharpest photo stands for its group, or the ones that the user included.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [curator/dedup.py](../../../../../../curator/dedup.py) | [curator/images.py](../../../../../../curator/images.py) | Decodes photos | Python call |
| [curator/dedup.py](../../../../../../curator/dedup.py) | [curator/dates.py](../../../../../../curator/dates.py) | Reads the EXIF date | Python call |
