---
type: C4 Component
title: Face models
status: stable
groma:
  id: faces
  parent: program
  code:
    - scanner: python
      file: curator/faces.py
  technology: YuNet and SFace, with OpenCV
description: Finds and describes faces, and measures their sharpness and lightness
---

The only part that knows how to use the face models. One set finds faces and describes them, for People and People Coverage; its model for descriptions has to be installed. The other only finds them, for improvements, and is part of the app. The names of all measurements made here begin with `faces:`.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [curator/faces.py](../../../../../../curator/faces.py) | [curator/images.py](../../../../../../curator/images.py) | Decodes photos | Python call |
| [curator/faces.py](../../../../../../curator/faces.py) | [curator/export.py](../../../../../../curator/export.py) | Matches export colours | Python call |
| [curator/faces.py](../../../../../../curator/faces.py) | [curator/models.py](../../../../../../curator/models.py) | Describes its model files | Python call |
