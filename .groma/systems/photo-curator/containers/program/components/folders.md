---
type: C4 Component
title: Photo folders
status: stable
groma:
  id: folders
  parent: program
  code:
    - scanner: python
      file: curator/folders.py
description: Lists the photos of a folder and refuses folders that cannot be used
---

Refuses a photo folder that contains the app's own data, cache or settings, because the app writes there. It also has the rules for file types and RAW+JPG pairs, and tells whether two names are of the same folder.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [curator/folders.py](../../../../../../curator/folders.py) | [curator/paths.py](../../../../../../curator/paths.py) | Protects the photo folder | Python call |
| [Photo folders](folders.md "folders") | [Operating system](../../../../../externals/operating-system.md "operating-system") | Lists photos | File system, read only |
