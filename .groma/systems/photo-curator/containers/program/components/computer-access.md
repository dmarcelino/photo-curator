---
type: C4 Component
title: Folder picker and cards
status: stable
groma:
  id: computer-access
  parent: program
  code:
    - scanner: python
      file: web/system.py
  technology: osascript on macOS, PowerShell on Windows
description: Finds photo folders on the computer for the page
---

Opens the system's own folder dialog, looks for camera folders on mounted memory cards, and keeps the list of recent folders. On Linux there is no dialog, so the user types the path.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [web/system.py](../../../../../../web/system.py) | [curator/paths.py](../../../../../../curator/paths.py) | Finds the recents file | Python call |
| [Folder picker and cards](computer-access.md "computer-access") | [Operating system](../../../../../externals/operating-system.md "operating-system") | Opens folder dialogs | osascript or PowerShell |
