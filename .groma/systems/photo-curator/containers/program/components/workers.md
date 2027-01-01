---
type: C4 Component
title: Worker threads
status: stable
groma:
  id: workers
  parent: program
  code:
    - scanner: python
      file: curator/workers.py
description: Works on several photos at the same time
---

Workers only measure or write files. The results are used in the thread of the step and in the order of the photos, so the outcome does not depend on how many run at once. Half of the processor cores are used, at most eight.
