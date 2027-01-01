---
type: C4 Component
title: Saved data access
status: stable
groma:
  id: store
  parent: program
  code:
    - scanner: python
      file: curator/store.py
  technology: sqlite3
description: Reads and writes the saved data
---

The only part that opens the SQLite file. It recognises photos that were renamed or moved by their content, upgrades older formats, and sets a damaged file aside instead of deleting it. Every photo is a short transaction of its own, so the page and the command line can work at the same time.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [curator/store.py](../../../../../../curator/store.py) | [curator/paths.py](../../../../../../curator/paths.py) | Finds the data folder | Python call |
| [curator/store.py](../../../../../../curator/store.py) | [Measurements](../../saved-data/components/measurements.md "measurements") | Saves measurements | SQL |
| [curator/store.py](../../../../../../curator/store.py) | [User decisions](../../saved-data/components/user-decisions.md "user-decisions") | Saves user decisions | SQL |
| [curator/store.py](../../../../../../curator/store.py) | [Run records](../../saved-data/components/run-records.md "run-records") | Saves run records | SQL |
