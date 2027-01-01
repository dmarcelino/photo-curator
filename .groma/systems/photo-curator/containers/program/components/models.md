---
type: C4 Component
title: Model files
status: stable
groma:
  id: models
  parent: program
  code:
    - scanner: python
      file: curator/models.py
description: Loads, checks, installs and removes model files
---

Small models are part of the app, in `curator/included/`. The one that tells faces apart is installed in the data folder on request. Every file is checked against a fixed checksum whenever it is loaded. The only code that contacts another computer is here, and it only runs when the user asks for the installation. A file that the user downloaded by hand works too.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [curator/models.py](../../../../../../curator/models.py) | [curator/paths.py](../../../../../../curator/paths.py) | Finds the data folder | Python call |
| [Model files](models.md "models") | [OpenCV Zoo](../../../../../externals/opencv-zoo.md "opencv-zoo") | Downloads a model file | HTTPS |
