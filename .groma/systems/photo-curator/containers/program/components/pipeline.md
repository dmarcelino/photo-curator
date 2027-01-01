---
type: C4 Component
title: Analysis pipeline
status: stable
groma:
  id: pipeline
  parent: program
  code:
    - scanner: python
      file: curator/pipeline.py
description: Does the work of each step for one folder, the same for page and command line
---

`Analysis` has a method for each part of the work: narrowing to a range of dates, culling, grouping, scoring, finding people, and looking for crops and brighter versions. The page calls them step by step; `run()` calls them all for the command line.

The settings are defined here once, with their defaults and limits, and with which earlier results a changed setting makes outdated.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [curator/pipeline.py](../../../../../../curator/pipeline.py) | [curator/folders.py](../../../../../../curator/folders.py) | Lists the photos | Python call |
| [curator/pipeline.py](../../../../../../curator/pipeline.py) | [curator/store.py](../../../../../../curator/store.py) | Reads user decisions | Python call |
| [curator/pipeline.py](../../../../../../curator/pipeline.py) | [curator/workers.py](../../../../../../curator/workers.py) | Measures in parallel | Python call |
| [curator/pipeline.py](../../../../../../curator/pipeline.py) | [curator/measure.py](../../../../../../curator/measure.py) | Measures photos | Python call |
| [curator/pipeline.py](../../../../../../curator/pipeline.py) | [curator/dates.py](../../../../../../curator/dates.py) | Applies the date range | Python call |
| [curator/pipeline.py](../../../../../../curator/pipeline.py) | [curator/dedup.py](../../../../../../curator/dedup.py) | Groups similar photos | Python call |
| [curator/pipeline.py](../../../../../../curator/pipeline.py) | [curator/ranking.py](../../../../../../curator/ranking.py) | Builds photo scores | Python call |
| [curator/pipeline.py](../../../../../../curator/pipeline.py) | [curator/faces.py](../../../../../../curator/faces.py) | Gets face measurements | Python call |
| [curator/pipeline.py](../../../../../../curator/pipeline.py) | [curator/bodies.py](../../../../../../curator/bodies.py) | Gets the body measurement | Python call |
| [curator/pipeline.py](../../../../../../curator/pipeline.py) | [curator/decide.py](../../../../../../curator/decide.py) | Assigns tiers and selects | Python call |
| [curator/pipeline.py](../../../../../../curator/pipeline.py) | [curator/people.py](../../../../../../curator/people.py) | Groups faces into people | Python call |
| [curator/pipeline.py](../../../../../../curator/pipeline.py) | [curator/coverage.py](../../../../../../curator/coverage.py) | Covers everyone | Python call |
| [curator/pipeline.py](../../../../../../curator/pipeline.py) | [curator/crops.py](../../../../../../curator/crops.py) | Gets crop suggestions | Python call |
| [curator/pipeline.py](../../../../../../curator/pipeline.py) | [curator/brighter.py](../../../../../../curator/brighter.py) | Gets brighter suggestions | Python call |
| [curator/pipeline.py](../../../../../../curator/pipeline.py) | [curator/improvements.py](../../../../../../curator/improvements.py) | Searches for improvements | Python call |
