---
type: C4 Component
title: Page server
status: stable
groma:
  id: page-server
  parent: program
  code:
    - scanner: python
      file: web/app.py
    - scanner: python
      file: photo_curator.py
    - scanner: python
      file: web/__init__.py
  technology: Flask
description: Accepts the requests of the page and answers them
---

The Flask app with its routes, and the only part that knows Flask. It refuses requests that come from another site or are for another address, and serves only photos in the current folder or a recently used one. A route checks the request, calls another part and answers: most rules are in Session, and the work of a step in Step runner. `photo_curator.py` starts it, reachable only from this computer.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [web/app.py](../../../../../../web/app.py) | [web/steps.py](../../../../../../web/steps.py) | Starts steps | Python call, then a thread |
| [web/app.py](../../../../../../web/app.py) | [web/session.py](../../../../../../web/session.py) | Uses the session | Python call |
| [web/app.py](../../../../../../web/app.py) | [web/pictures.py](../../../../../../web/pictures.py) | Gets pictures | Python call |
| [web/app.py](../../../../../../web/app.py) | [web/system.py](../../../../../../web/system.py) | Asks for folders | Python call |
| [web/app.py](../../../../../../web/app.py) | [curator/folders.py](../../../../../../curator/folders.py) | Checks the photo folder | Python call |
| [web/app.py](../../../../../../web/app.py) | [curator/export.py](../../../../../../curator/export.py) | Checks the output folder | Python call |
| [web/app.py](../../../../../../web/app.py) | [curator/people.py](../../../../../../curator/people.py) | Groups faces for People | Python call |
| [web/app.py](../../../../../../web/app.py) | [curator/pipeline.py](../../../../../../curator/pipeline.py) | Gets setting limits | Python call |
| [web/app.py](../../../../../../web/app.py) | [curator/models.py](../../../../../../curator/models.py) | Lists missing model files | Python call |
