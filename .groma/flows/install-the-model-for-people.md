---
type: Groma Flow
title: Install the model for People
description: The only time that the app contacts another computer
groma:
  id: install-the-model-for-people
---

The address, the size and the checksum of the file are fixed in the code, and nothing in a request changes them. The command line has the same installation, and can also take the file from a folder.

## Steps

| From | To | Action |
| --- | --- | --- |
| [Photographer](../actors/photographer.md "photographer") | [Page script](../systems/photo-curator/containers/page/components/page-script.md "page-script") | Press Install in People or Rank |
| [Page script](../systems/photo-curator/containers/page/components/page-script.md "page-script") | [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | Ask for the installation |
| [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | [Step runner](../systems/photo-curator/containers/program/components/steps.md "steps") | Start the download in a thread, or join the one that runs |
| [Step runner](../systems/photo-curator/containers/program/components/steps.md "steps") | [Model files](../systems/photo-curator/containers/program/components/models.md "models") | Install the files that are missing or damaged |
| [Model files](../systems/photo-curator/containers/program/components/models.md "models") | [OpenCV Zoo](../externals/opencv-zoo.md "opencv-zoo") | Download the file, with nothing about the user in the request |
| [Model files](../systems/photo-curator/containers/program/components/models.md "models") | [App's own folders](../systems/photo-curator/containers/program/components/paths.md "paths") | Put it in the data folder, if it is exactly the expected one |
| [Page script](../systems/photo-curator/containers/page/components/page-script.md "page-script") | [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | Ask for the progress until it has ended |
