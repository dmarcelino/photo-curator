---
type: C4 Component
title: Measurements
description: What was measured for each photo
status: stable
groma:
  id: measurements
  parent: saved-data
  technology: SQLite tables photo, measurement
---

Each photo is known by its folder and name, and by a checksum of its content. What a measurement step found is saved under that checksum, the name of the step and its version, so it survives renaming and moving, and a raised version makes old values unused. Names of measurements made from faces begin with `faces:`, so that all face data can be deleted together.
