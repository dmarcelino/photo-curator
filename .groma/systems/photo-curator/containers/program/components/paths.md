---
type: C4 Component
title: App's own folders
status: stable
groma:
  id: paths
  parent: program
  code:
    - scanner: python
      file: curator/paths.py
description: Says where the data, the cache and the recent folders are
---

Chooses the places for each operating system, and keeps the cache folder private to the user. It also tells whether a path is inside a folder, also through links and other spellings, which protects the photo folder.
