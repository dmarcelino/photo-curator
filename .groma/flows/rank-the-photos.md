---
type: Groma Flow
title: Rank the photos
description: From the photos that are left to the TOP N
groma:
  id: rank-the-photos
---

Rank takes the photos that a complete Dedup or Cull of the folder handed on, or else the whole folder. The scores are measured once; the TOP N is made from them whenever the page asks, so new weights need no new run.

## Steps

| From | To | Action |
| --- | --- | --- |
| [Photographer](../actors/photographer.md "photographer") | [Page script](../systems/photo-curator/containers/page/components/page-script.md "page-script") | Press Start in Rank |
| [Page script](../systems/photo-curator/containers/page/components/page-script.md "page-script") | [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | Ask to start Rank |
| [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | [Step runner](../systems/photo-curator/containers/program/components/steps.md "steps") | Claim the step and start its thread |
| [Step runner](../systems/photo-curator/containers/program/components/steps.md "steps") | [Model files](../systems/photo-curator/containers/program/components/models.md "models") | Load the face models, if People Coverage is on |
| [Step runner](../systems/photo-curator/containers/program/components/steps.md "steps") | [Session](../systems/photo-curator/containers/program/components/session.md "session") | Find out which earlier results Rank can build on |
| [Step runner](../systems/photo-curator/containers/program/components/steps.md "steps") | [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | Score the photos, and then also those that are left out |
| [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | [Measurement](../systems/photo-curator/containers/program/components/measure.md "measure") | Get the sub-scores of each photo |
| [Measurement](../systems/photo-curator/containers/program/components/measure.md "measure") | [Photo scoring](../systems/photo-curator/containers/program/components/ranking.md "ranking") | Calculate the sub-scores that are not saved yet |
| [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | [Face models](../systems/photo-curator/containers/program/components/faces.md "faces") | Find the faces and how sharp they are, if People Coverage is on |
| [Step runner](../systems/photo-curator/containers/program/components/steps.md "steps") | [Session](../systems/photo-curator/containers/program/components/session.md "session") | Publish the scores and what is known about people |
| [Page script](../systems/photo-curator/containers/page/components/page-script.md "page-script") | [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | Ask for the progress and the ranking |
| [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | [Session](../systems/photo-curator/containers/program/components/session.md "session") | Make the TOP N |
| [Session](../systems/photo-curator/containers/program/components/session.md "session") | [Selection rules](../systems/photo-curator/containers/program/components/decide.md "decide") | Weigh the scores and select the best, if People Coverage is off |
| [Session](../systems/photo-curator/containers/program/components/session.md "session") | [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | Select with People Coverage, if it is on |
| [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | [People grouping](../systems/photo-curator/containers/program/components/people.md "people") | Group the faces into people |
| [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | [People Coverage](../systems/photo-curator/containers/program/components/coverage.md "coverage") | Choose photos so that as many people as possible appear |
