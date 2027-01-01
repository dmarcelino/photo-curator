---
type: C4 Container
title: Saved data
status: stable
groma:
  id: saved-data
  parent: photo-curator
  technology: SQLite
description: Measurements, user decisions and run records, in one file
---

The file `photo-curator.db` in a private data folder of the user, or in the folder that `PHOTOCURATOR_DATA` names. Opening it with a newer version of the app upgrades its format. It has no copies of photos.

Not in here, but in files of their own: the installed model file (in the same data folder), thumbnails and previews (in the temporary folder of the system) and the list of recent folders (in the home folder).
