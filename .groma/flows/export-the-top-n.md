---
type: Groma Flow
title: Export the TOP N
description: The selected photos become files in a new folder
groma:
  id: export-the-top-n
---

Runs next to any step, on its own copy of the selection. An exact copy is never cropped or brightened, and the result says so.

## Steps

| From | To | Action |
| --- | --- | --- |
| [Photographer](../actors/photographer.md "photographer") | [Page script](../systems/photo-curator/containers/page/components/page-script.md "page-script") | Choose a profile and press Export |
| [Page script](../systems/photo-curator/containers/page/components/page-script.md "page-script") | [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | Ask for the export |
| [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | [Session](../systems/photo-curator/containers/program/components/session.md "session") | Get the TOP N with the accepted crops and brighter versions |
| [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | [Photo export](../systems/photo-curator/containers/program/components/export.md "export") | Refuse an output folder that is missing or inside the photo folder |
| [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | [Step runner](../systems/photo-curator/containers/program/components/steps.md "steps") | Start the export in a thread |
| [Step runner](../systems/photo-curator/containers/program/components/steps.md "steps") | [Photo export](../systems/photo-curator/containers/program/components/export.md "export") | Create a new folder and export photo by photo |
| [Photo export](../systems/photo-curator/containers/program/components/export.md "export") | [Photo decoding](../systems/photo-curator/containers/program/components/images.md "images") | Decode the photo, in full detail if the profile needs it |
| [Photo export](../systems/photo-curator/containers/program/components/export.md "export") | [Crop suggestions](../systems/photo-curator/containers/program/components/crops.md "crops") | Turn an accepted crop into pixels |
| [Photo export](../systems/photo-curator/containers/program/components/export.md "export") | [Brighter versions](../systems/photo-curator/containers/program/components/brighter.md "brighter") | Apply an accepted brighter version |
| [Photo export](../systems/photo-curator/containers/program/components/export.md "export") | [Operating system](../externals/operating-system.md "operating-system") | Write the file, check it, and only then give it its final name |
| [Page script](../systems/photo-curator/containers/page/components/page-script.md "page-script") | [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | Ask for the progress and the result |
