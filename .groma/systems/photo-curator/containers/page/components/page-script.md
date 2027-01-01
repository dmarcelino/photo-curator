---
type: C4 Component
title: Page script
status: stable
groma:
  id: page-script
  parent: page
  code:
    - scanner: javascript
      file: web/static/page.js
description: Shows the steps and sends what the user does to the program
---

Draws the settings, the photos of each step, the large view with crops and brighter versions, People and the export. It has a copy of what the program remembers: it takes the folder and the settings from there when it is loaded, and polls the progress while a step runs. A changed setting is sent at once, with only what was changed in this window.

**God Mode** is in this script: it starts Cull, Dedup and Rank one after the other and then opens Finish, where it also searches for improvements if the user switched those on. It only goes on after a step that finished.

## Relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [web/static/page.js](../../../../../../web/static/page.js) | [web/app.py](../../../../../../web/app.py) | Controls the app | JSON over HTTP on 127.0.0.1 |

## Derived relationships

| Source | Target | Description | Technology |
| --- | --- | --- | --- |
| [web/static/page.js](../../../../../../web/static/page.js) | [web/app.py](../../../../../../web/app.py) | Calls HTTP endpoints: GET /api/exif, GET /api/people, GET /api/progress/:step, GET /api/ranges, GET /api/shortcuts, POST /api/dates, POST /api/install/people, POST /api/people/delete, POST /api/stop/:step | javascript, python |
