---
type: C4 Component
title: Command line
status: stable
groma:
  id: cli
  parent: program
  code:
    - scanner: python
      file: curator/cli.py
    - scanner: python
      file: curator/__main__.py
    - scanner: python
      file: curator/__init__.py
  technology: argparse
description: Runs the whole analysis, checks the installation and manages models
---

`run` does Cull, Dedup and Rank for a folder in one go and lists the selected photos, or exports them if an output folder is given. It follows what the user decided on the page, and saves a record of each run. Results go to the standard output, as text or JSON, and messages to the standard error output. `doctor` checks what can be used, and `models` installs or removes what People needs and deletes what was measured for it or for suggestions.

It calls the core directly and sends no requests to the page server.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [curator/cli.py](../../../../../../curator/cli.py) | [curator/pipeline.py](../../../../../../curator/pipeline.py) | Runs all steps | Python call |
| [curator/cli.py](../../../../../../curator/cli.py) | [curator/store.py](../../../../../../curator/store.py) | Records each run | Python call |
| [curator/cli.py](../../../../../../curator/cli.py) | [curator/models.py](../../../../../../curator/models.py) | Loads and installs models | Python call |
| [curator/cli.py](../../../../../../curator/cli.py) | [curator/export.py](../../../../../../curator/export.py) | Exports the selection | Python call |
| [curator/cli.py](../../../../../../curator/cli.py) | [curator/folders.py](../../../../../../curator/folders.py) | Checks the photo folder | Python call |
