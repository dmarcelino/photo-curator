---
type: C4 Component
title: People grouping
status: stable
groma:
  id: people
  parent: program
  code:
    - scanner: python
      file: curator/people.py
description: Groups faces into anonymous people
---

Compares the numeric descriptions of faces. Two faces in one photo are never the same person, and when in doubt one person becomes two groups. People have no lasting identity: the groups are made anew each time, and someone is ignored only if all their faces are.
