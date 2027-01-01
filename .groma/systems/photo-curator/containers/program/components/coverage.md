---
type: C4 Component
title: People Coverage
status: stable
groma:
  id: coverage
  parent: program
  code:
    - scanner: python
      file: curator/coverage.py
description: Selects photos so that as many people as possible appear
---

An optional replacement for the standard selection. It starts from the same scores, adds photos for people who are missing and drops ones that nobody needs. It works from values only and can miss someone who would have fitted in, so the app says "not covered" and never that it is impossible.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [curator/coverage.py](../../../../../../curator/coverage.py) | [curator/decide.py](../../../../../../curator/decide.py) | Shares selection rules | Python call |
