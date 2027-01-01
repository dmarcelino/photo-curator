---
type: C4 Component
title: Page pictures
status: stable
groma:
  id: pictures
  parent: program
  code:
    - scanner: python
      file: web/pictures.py
description: Makes thumbnails, previews and photo details for the page
---

Writes small JPEGs to the cache folder and gives each an address that changes with the photo. Previews of crops and brighter versions are made with the code of the export, so that they look like the exported photo. It also reads the details for the large view, such as camera and exposure. It works only from its arguments and knows nothing about the session.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [web/pictures.py](../../../../../../web/pictures.py) | [curator/images.py](../../../../../../curator/images.py) | Decodes photos | Python call |
| [web/pictures.py](../../../../../../web/pictures.py) | [curator/export.py](../../../../../../curator/export.py) | Renders previews | Python call |
| [web/pictures.py](../../../../../../web/pictures.py) | [curator/paths.py](../../../../../../curator/paths.py) | Finds the cache folder | Python call |
