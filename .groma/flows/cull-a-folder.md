---
type: Groma Flow
title: Cull a folder
description: From a chosen folder to a tier for each photo
groma:
  id: cull-a-folder
---

Every step of the page starts and ends like this one; only the work in the middle differs. Dedup, Rank and People build on the same `Analysis`, and use saved measurements where there are any.

## Steps

| From | To | Action |
| --- | --- | --- |
| [Photographer](../actors/photographer.md "photographer") | [Page script](../systems/photo-curator/containers/page/components/page-script.md "page-script") | Choose a folder and press Start |
| [Page script](../systems/photo-curator/containers/page/components/page-script.md "page-script") | [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | Ask to start Cull, with the settings that the window shows |
| [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | [Photo folders](../systems/photo-curator/containers/program/components/folders.md "folders") | Refuse a folder that is missing or that has the app's own data in it |
| [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | [Step runner](../systems/photo-curator/containers/program/components/steps.md "steps") | Claim the step, or refuse because another one runs, and start its thread |
| [Step runner](../systems/photo-curator/containers/program/components/steps.md "steps") | [Session](../systems/photo-curator/containers/program/components/session.md "session") | Empty the last results, so that Rank no longer uses an older Dedup |
| [Step runner](../systems/photo-curator/containers/program/components/steps.md "steps") | [Saved data access](../systems/photo-curator/containers/program/components/store.md "store") | Open the saved data |
| [Step runner](../systems/photo-curator/containers/program/components/steps.md "steps") | [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | Measure the photos, as long as nobody presses Stop |
| [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | [Photo folders](../systems/photo-curator/containers/program/components/folders.md "folders") | List the photos |
| [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | [Worker threads](../systems/photo-curator/containers/program/components/workers.md "workers") | Work on several photos at the same time |
| [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | [Measurement](../systems/photo-curator/containers/program/components/measure.md "measure") | Get the sharpness and the quality of each photo |
| [Measurement](../systems/photo-curator/containers/program/components/measure.md "measure") | [Saved data access](../systems/photo-curator/containers/program/components/store.md "store") | Take saved values, or save new ones at once |
| [Measurement](../systems/photo-curator/containers/program/components/measure.md "measure") | [Photo decoding](../systems/photo-curator/containers/program/components/images.md "images") | Decode a photo that has no saved values |
| [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | [Selection rules](../systems/photo-curator/containers/program/components/decide.md "decide") | Give each photo a tier, except where the user set one |
| [Step runner](../systems/photo-curator/containers/program/components/steps.md "steps") | [Session](../systems/photo-curator/containers/program/components/session.md "session") | Publish the photos and their tiers, also while the step runs |
| [Page script](../systems/photo-curator/containers/page/components/page-script.md "page-script") | [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | Ask for the progress until the step has ended |
