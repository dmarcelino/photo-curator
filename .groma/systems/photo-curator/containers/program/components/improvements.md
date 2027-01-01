---
type: C4 Component
title: Improvement search
status: stable
groma:
  id: improvements
  parent: program
  code:
    - scanner: python
      file: curator/improvements.py
description: Knows which improvements can be suggested and looks for them
---

Lists the kinds of improvement, now crops and brighter versions, with the setting, the models and the measurement of each. A search looks for faces once and then for each kind in turn, by calling back into the Analysis that it was given. Only the selected photos are searched.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [curator/improvements.py](../../../../../../curator/improvements.py) | [curator/pipeline.py](../../../../../../curator/pipeline.py) | Runs each search | Methods of the given Analysis |
| [curator/improvements.py](../../../../../../curator/improvements.py) | [curator/faces.py](../../../../../../curator/faces.py) | Names the face model | Python call |
| [curator/improvements.py](../../../../../../curator/improvements.py) | [curator/bodies.py](../../../../../../curator/bodies.py) | Names the body model | Python call |
