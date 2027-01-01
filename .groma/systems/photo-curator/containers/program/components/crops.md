---
type: C4 Component
title: Crop suggestions
status: stable
groma:
  id: crops
  parent: program
  code:
    - scanner: python
      file: curator/crops.py
description: Suggests closer crops where people are far away
---

Works from the places of faces and bodies only. It avoids cutting anyone off and suggests nothing when in doubt. It also says which faces a photo is about, which the brighter versions use too.
