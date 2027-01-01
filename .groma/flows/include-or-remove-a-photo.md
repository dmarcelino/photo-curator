---
type: Groma Flow
title: Include or remove a photo
description: A decision is saved and changes the selection at once
groma:
  id: include-or-remove-a-photo
---

The selection follows without measuring anything. What cannot follow, such as an included photo that the ranking does not have, waits for the next start of Rank, and the page says so. The photo folder is not touched.

## Steps

| From | To | Action |
| --- | --- | --- |
| [Photographer](../actors/photographer.md "photographer") | [Page script](../systems/photo-curator/containers/page/components/page-script.md "page-script") | Include or remove a photo |
| [Page script](../systems/photo-curator/containers/page/components/page-script.md "page-script") | [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | Send the decision for this photo |
| [Page server](../systems/photo-curator/containers/program/components/page-server.md "page-server") | [Session](../systems/photo-curator/containers/program/components/session.md "session") | Accept it only for a photo that a step has in its results |
| [Session](../systems/photo-curator/containers/program/components/session.md "session") | [Saved data access](../systems/photo-curator/containers/program/components/store.md "store") | Save the decision |
| [Saved data access](../systems/photo-curator/containers/program/components/store.md "store") | [User decisions](../systems/photo-curator/containers/saved-data/components/user-decisions.md "user-decisions") | Replace the earlier decision about this photo in its folder |
| [Session](../systems/photo-curator/containers/program/components/session.md "session") | [Selection rules](../systems/photo-curator/containers/program/components/decide.md "decide") | Make the TOP N again, from the scores that are there |
