---
type: Groma Flow
title: Run from the command line
description: One command does all steps and can export the result
groma:
  id: run-from-the-command-line
---

Uses the same core and the same saved data as the page, and follows what the user decided there. The page server does not have to run.

## Steps

| From | To | Action |
| --- | --- | --- |
| [Photographer](../actors/photographer.md "photographer") | [Command line](../systems/photo-curator/containers/program/components/cli.md "cli") | Run the command with a photo folder and options |
| [Command line](../systems/photo-curator/containers/program/components/cli.md "cli") | [Photo folders](../systems/photo-curator/containers/program/components/folders.md "folders") | Refuse a folder that cannot be used |
| [Command line](../systems/photo-curator/containers/program/components/cli.md "cli") | [Model files](../systems/photo-curator/containers/program/components/models.md "models") | Load the models that the options need |
| [Command line](../systems/photo-curator/containers/program/components/cli.md "cli") | [Saved data access](../systems/photo-curator/containers/program/components/store.md "store") | Open the saved data and begin a run record |
| [Saved data access](../systems/photo-curator/containers/program/components/store.md "store") | [Run records](../systems/photo-curator/containers/saved-data/components/run-records.md "run-records") | Save the settings of the run |
| [Command line](../systems/photo-curator/containers/program/components/cli.md "cli") | [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | Run Cull, Dedup and Rank, and what the options ask for |
| [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | [Saved data access](../systems/photo-curator/containers/program/components/store.md "store") | Read what the user decided on the page |
| [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | [Measurement](../systems/photo-curator/containers/program/components/measure.md "measure") | Measure the photos, or reuse saved values |
| [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | [Similar photos](../systems/photo-curator/containers/program/components/dedup.md "dedup") | Group similar photos |
| [Analysis pipeline](../systems/photo-curator/containers/program/components/pipeline.md "pipeline") | [Selection rules](../systems/photo-curator/containers/program/components/decide.md "decide") | Select the photos, with a reason for each |
| [Command line](../systems/photo-curator/containers/program/components/cli.md "cli") | [Photo export](../systems/photo-curator/containers/program/components/export.md "export") | Export the selection, if an output folder is given |
| [Photo export](../systems/photo-curator/containers/program/components/export.md "export") | [Operating system](../externals/operating-system.md "operating-system") | Write the files to a new folder |
| [Command line](../systems/photo-curator/containers/program/components/cli.md "cli") | [Saved data access](../systems/photo-curator/containers/program/components/store.md "store") | Complete the run record with the outcome |
| [Saved data access](../systems/photo-curator/containers/program/components/store.md "store") | [Run records](../systems/photo-curator/containers/saved-data/components/run-records.md "run-records") | Save the outcome and the decision for each photo |
