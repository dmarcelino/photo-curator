---
type: C4 Actor
title: Photographer
description: Wants the best photos of a folder
status: stable
groma:
  id: photographer
---

Comes home with many photos and wants the best ones, without sorting them by hand and without changing the originals. Reviews them on the page, or runs everything on the command line, for example from a script. The app is for one user on their own computer.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [Photographer](photographer.md "photographer") | [Page script](../systems/photo-curator/containers/page/components/page-script.md "page-script") | Reviews and selects photos | Browser |
| [Photographer](photographer.md "photographer") | [Command line](../systems/photo-curator/containers/program/components/cli.md "cli") | Runs the whole analysis | Terminal |
