---
type: C4 Container
title: Python program
status: stable
groma:
  id: program
  parent: photo-curator
  technology: Python 3.14, Flask, OpenCV, NumPy, Pillow
description: The page server and the command line, on one shared core
---

One code base with two ways to start it, each a process of its own. `photo_curator.py` serves the page on `127.0.0.1`; the packaged versions start this one. `python -m curator` is the command line, for those who run from source. Both can use the saved data at the same time.

The core in `curator/` is a library inside each process, not an application, and knows neither Flask nor the page. Measuring is slow, so its results are saved; deciding is fast and works from those values. That is why other settings give a new selection at once. Several photos are measured at the same time in threads.
