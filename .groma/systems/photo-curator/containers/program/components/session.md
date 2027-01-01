---
type: C4 Component
title: Session
status: stable
groma:
  id: session
  parent: program
  code:
    - scanner: python
      file: web/session.py
description: What the app remembers while it runs, and the rules about it
---

Holds the chosen folder, the settings and the results of each step. It decides what a step can build on: Rank uses a complete Dedup of the same folder, or else what Cull kept, or else the whole folder. It makes the TOP N whenever the page asks for it, without measuring anything.

It also takes what the user marks, includes, removes, ignores and accepts, saves it, and updates the results that it holds. It is gone when the app ends, except for what was saved.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [web/session.py](../../../../../../web/session.py) | [curator/decide.py](../../../../../../curator/decide.py) | Selects the TOP N | Python call |
| [web/session.py](../../../../../../web/session.py) | [curator/pipeline.py](../../../../../../curator/pipeline.py) | Applies People Coverage | Python call |
| [web/session.py](../../../../../../web/session.py) | [curator/people.py](../../../../../../curator/people.py) | Orders faces | Python call |
| [web/session.py](../../../../../../web/session.py) | [curator/store.py](../../../../../../curator/store.py) | Saves user decisions | Python call |
| [web/session.py](../../../../../../web/session.py) | [web/pictures.py](../../../../../../web/pictures.py) | Gets picture addresses | Python call |
