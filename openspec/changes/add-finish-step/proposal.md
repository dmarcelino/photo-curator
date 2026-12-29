# Proposal

## Why

Rank does two jobs: it decides which photos are selected, and also how they look and where they go. Its panel has become so long that the export controls are below the visible part, and another improvement, brighter faces, is planned. Photo apps such as Aftershoot, Imagen and darktable also separate choosing photos from improving them.

## What Changes

- A new step, **4 · Finish**, has everything that happens to the photos that were selected: suggestions for crops, and the export.
- Rank keeps what decides which photos are selected: the weights, TOP N, People Coverage and the score details.
- Rank and Finish show the same TOP N. **Changing between them keeps it**, and nothing is measured again. Until now, changing the step cleared the photos.
- Looking for crops becomes a search of its own, started in Finish. Rank no longer does it. Stopping the search leaves the TOP N as it is.
- Exporting works as soon as a folder is ranked, with or without a search.
- Photos can be removed from the selection in both steps.
- God Mode ends in Finish. If suggestions for crops are switched on, it looks for them too.
- If the user changes in Cull whether a photo is kept, Rank and Finish say that the TOP N is from before that.

Not in this change: brighter faces or any other new improvement, changes to the rules for crops, a separate export step, editing by hand, and other export profiles.

## Capabilities

### New Capabilities

- `finish-step`: What belongs to Finish and what to Rank, how both share the TOP N, when a ranking is needed or out of date, how improvements are looked for, and where God Mode ends.

### Modified Capabilities

- `crop-suggestions`: Suggestions are switched on, looked for, shown and accepted in Finish instead of Rank.
- `photo-export`: The export is in Finish, says how many photos it will export, and doesn't need a search for improvements.

## Impact

- **Code**: the page and its routes in `photo_curator.py`, and a small addition to `curator/pipeline.py`. The rules for crops, the selection and the export itself stay as they are.
- **Local API**: a new step `finish` for running, stopping and progress. Running `rank` no longer looks for crops.
- **Command line**: unchanged. `run` gives the same results, with the same options.
- **Saved data**: unchanged. Accepted crops and everything that was measured still apply.
- **Speed**: Rank is faster with suggestions for crops switched on. Rank and the search together take about as long as Rank did before.
- **Dependencies, privacy and packaging**: unchanged.
- **Docs**: `README.md`, `docs/index.html`, and the three `READ ME.txt` files.
