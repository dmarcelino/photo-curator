---
type: C4 Container
title: Page
status: stable
groma:
  id: page
  parent: photo-curator
  technology: HTML, CSS and JavaScript in the browser
description: The page in the browser, where photos are reviewed and selected
---

Served by the Python program on the same computer, as plain files without a build step: markup in `web/templates/page.html`, styles in `web/static/page.css` and one script. The program fills in the default and the limits of each setting and the export profiles. Its security policy only allows content from the local app.
