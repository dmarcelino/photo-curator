---
type: C4 Component
title: Body model
status: stable
groma:
  id: bodies
  parent: program
  code:
    - scanner: python
      file: curator/bodies.py
  technology: NanoDet, with OpenCV
description: Finds whole bodies, so that no crop cuts someone off
---

The only part that knows how to use the body model, which is part of the app. It is only used for crop suggestions, in photos with distant people.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [curator/bodies.py](../../../../../../curator/bodies.py) | [curator/images.py](../../../../../../curator/images.py) | Decodes photos | Python call |
| [curator/bodies.py](../../../../../../curator/bodies.py) | [curator/models.py](../../../../../../curator/models.py) | Describes its model files | Python call |
