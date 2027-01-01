---
type: C4 System
title: Photo Curator
status: stable
groma:
  id: photo-curator
description: Selects the best photos of a folder and exports them, locally
---

The photographer goes through four steps. **Cull** sorts out blurry photos, **Dedup** groups similar ones, **Rank** scores them and selects the best (the TOP N), and **Finish** improves and exports those. **People** is a view next to them that shows who is in which photos.

Two rules shape the design. The photo folder is only ever read: "blurry" and "duplicate" are labels, and exports go to a new folder outside it. And nothing leaves the computer: the only request to another one downloads the model file for recognising people, after the user asked for it.

Suggested crops and brighter versions only apply to exports, and only after the user accepted them.
