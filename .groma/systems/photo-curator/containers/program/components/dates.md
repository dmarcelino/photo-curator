---
type: C4 Component
title: Capture dates
status: stable
groma:
  id: dates
  parent: program
  code:
    - scanner: python
      file: curator/dates.py
description: Reads when photos were taken, and finds sessions
---

Times are kept as the text that the camera recorded, without a time zone. They are remembered while the app runs but not saved. Sessions, photos without a long gap between them, are the stops of the slider in Cull, and a range of dates limits which photos a step uses.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [curator/dates.py](../../../../../../curator/dates.py) | [curator/workers.py](../../../../../../curator/workers.py) | Reads in parallel | Python call |
| [curator/dates.py](../../../../../../curator/dates.py) | [curator/images.py](../../../../../../curator/images.py) | Opens RAW files | Python call |
