---
type: C4 Component
title: Step runner
status: stable
groma:
  id: steps
  parent: program
  code:
    - scanner: python
      file: web/steps.py
description: Starts a step of the page, does its work in a thread and ends it
---

Only one of Cull, Dedup, Rank, Finish and People runs at a time. A start claims the step, loads the models it needs, empties the last results and starts a thread. However a step ends, its outcome is set and it no longer counts as running. The measuring itself is done by the Analysis pipeline; this part chooses the photos, follows the progress, reacts to a Stop and publishes results in Session.

Reading dates, installing the model for People and exporting run next to any step.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [web/steps.py](../../../../../../web/steps.py) | [web/session.py](../../../../../../web/session.py) | Publishes results | Shared state in memory |
| [web/steps.py](../../../../../../web/steps.py) | [web/system.py](../../../../../../web/system.py) | Remembers recent folders | Python call |
| [web/steps.py](../../../../../../web/steps.py) | [curator/pipeline.py](../../../../../../curator/pipeline.py) | Runs the analysis | Python call |
| [web/steps.py](../../../../../../web/steps.py) | [curator/improvements.py](../../../../../../curator/improvements.py) | Searches for improvements | Python call |
| [web/steps.py](../../../../../../web/steps.py) | [curator/decide.py](../../../../../../curator/decide.py) | Filters photos | Python call |
| [web/steps.py](../../../../../../web/steps.py) | [curator/store.py](../../../../../../curator/store.py) | Opens the saved data | Python call |
| [web/steps.py](../../../../../../web/steps.py) | [curator/models.py](../../../../../../curator/models.py) | Loads and installs models | Python call |
| [web/steps.py](../../../../../../web/steps.py) | [curator/export.py](../../../../../../curator/export.py) | Exports the TOP N | Python call |
| [web/steps.py](../../../../../../web/steps.py) | [curator/dates.py](../../../../../../curator/dates.py) | Reads capture dates | Python call |
