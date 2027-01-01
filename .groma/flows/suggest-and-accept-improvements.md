---
type: Groma Flow
title: Suggest and accept improvements
description: Crops and brighter versions are found, shown and accepted
groma:
  id: suggest-and-accept-improvements
---

A suggestion never changes the selection, and nothing is used before the user accepts it. Accepted numbers are saved as they are, so later rules do not change them.

## Steps

| From | To | Action |
| --- | --- | --- |
| [Photographer](../actors/photographer.md "photographer") | [Page script](../systems/photo-curator/containers/page/components/page-script.md "page-script") | Switch on suggestions in Finish and press Start |
| [Page script](../systems/photo-curator/containers/page/components/page-script.md "page-script") | [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | Ask to start Finish |
| [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | [Step runner](../systems/photo-curator/containers/program/components/steps.md "steps") | Claim the step and start its thread |
| [Step runner](../systems/photo-curator/containers/program/components/steps.md "steps") | [Model files](../systems/photo-curator/containers/program/components/models.md "models") | Load and check the models that are part of the app |
| [Step runner](../systems/photo-curator/containers/program/components/steps.md "steps") | [Improvement search](../systems/photo-curator/containers/program/components/improvements.md "improvements") | Search the photos of the TOP N |
| [Improvement search](../systems/photo-curator/containers/program/components/improvements.md "improvements") | [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | Look for faces once, and then for each kind of improvement |
| [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | [Face models](../systems/photo-curator/containers/program/components/faces.md "faces") | Find the faces, and measure how light they are |
| [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | [Brighter versions](../systems/photo-curator/containers/program/components/brighter.md "brighter") | Suggest a brighter version where the main faces are dark |
| [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | [Body model](../systems/photo-curator/containers/program/components/bodies.md "bodies") | Find whole bodies where people are far away |
| [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | [Crop suggestions](../systems/photo-curator/containers/program/components/crops.md "crops") | Suggest crops that cut nobody off |
| [Step runner](../systems/photo-curator/containers/program/components/steps.md "steps") | [Session](../systems/photo-curator/containers/program/components/session.md "session") | Add the suggestions to the ranking |
| [Page script](../systems/photo-curator/containers/page/components/page-script.md "page-script") | [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | Get a preview of each version |
| [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | [Page pictures](../systems/photo-curator/containers/program/components/pictures.md "pictures") | Make the preview |
| [Page pictures](../systems/photo-curator/containers/program/components/pictures.md "pictures") | [Photo export](../systems/photo-curator/containers/program/components/export.md "export") | Render it with the code of the export |
| [Photographer](../actors/photographer.md "photographer") | [Page script](../systems/photo-curator/containers/page/components/page-script.md "page-script") | Accept a version, or keep the photo as it is |
| [Page script](../systems/photo-curator/containers/page/components/page-script.md "page-script") | [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | Send the choice, by its kind only |
| [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | [Session](../systems/photo-curator/containers/program/components/session.md "session") | Accept only what was suggested |
| [Session](../systems/photo-curator/containers/program/components/session.md "session") | [Saved data access](../systems/photo-curator/containers/program/components/store.md "store") | Save the accepted crop or brighter version |
