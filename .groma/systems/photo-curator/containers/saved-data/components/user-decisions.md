---
type: C4 Component
title: User decisions
description: What the photographer decided about photos and faces
status: stable
groma:
  id: user-decisions
  parent: saved-data
  technology: SQLite tables mark, decision, crop, brighter, ignored_face
---

Tiers set by hand, photos that are always or never in the selection, accepted crops and brighter versions, and ignored faces. They belong to a photo in its folder, not to its content: they survive renaming within the folder, but not moving the folder. Both the page and the command line follow them.
