---
type: C4 Component
title: Selection rules
status: stable
groma:
  id: decide
  parent: program
  code:
    - scanner: python
      file: curator/decide.py
description: Decides which photos are kept, left out and selected
---

Gives each photo a tier (sharp, soft or blurry) relative to its folder, unless the user set one by hand. Filters by file type and RAW+JPG pair, weighs the scores, and selects the best. Photos that the user included always get a place, except if a filter leaves them out. For the command line, it also says for each photo why it was selected or not.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [curator/decide.py](../../../../../../curator/decide.py) | [curator/folders.py](../../../../../../curator/folders.py) | Applies file type rules | Python call |
