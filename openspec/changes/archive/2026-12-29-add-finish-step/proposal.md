# Proposal

## Why

Rank does two jobs: it decides which photos are selected, and also how they look and where they go. Its panel has become so long that the export controls are below the visible part, and another improvement, brighter faces, is planned. Photo apps such as Aftershoot, Imagen and darktable also separate choosing photos from improving them.

## What Changes

- A new step, **4 · Finish**, has everything that happens to the photos that were selected: suggestions for crops, and the export.
- Rank keeps what decides which photos are selected: the weights, TOP N, People Coverage and the score details.
- Rank and Finish show the same TOP N. **Changing between them keeps it**, and nothing is measured again. Until now, changing the step cleared the photos.
- Looking for crops becomes a search of its own, started in Finish. Rank no longer does it. Stopping the search leaves the TOP N as it is.
- Exporting works as soon as a folder is ranked, with or without a search.
- Photos can be removed from the selection in both steps. In Rank, the next photo takes their place, as before. In Finish, nothing does, so that the user can finalise the selection.
- Without a chosen output folder, an export goes to a new folder with today's date in the user's Downloads folder, such as `2026-12-29_Photo_Curator_Photos`.
- The export converts several photos at the same time, which makes it faster and changes nothing in the files.
- God Mode ends in Finish. If suggestions for crops are switched on, it looks for them too.
- If the user changes in Cull whether a photo is kept, Rank and Finish say that the TOP N is from before that.

Not in this change: brighter faces or any other new improvement, changes to the rules for crops, a separate export step, editing by hand, and other export profiles.

## Capabilities

### New Capabilities

- `finish-step`: What belongs to Finish and what to Rank, how both share the TOP N, when a ranking is needed or out of date, how improvements are looked for, and where God Mode ends.

### Modified Capabilities

- `crop-suggestions`: Suggestions are switched on, looked for, shown and accepted in Finish instead of Rank.
- `people-coverage`: It chooses no other photo for one that the user removed in Finish.
- `photo-export`: The export is in Finish, says how many photos it will export, and doesn't need a search for improvements. It goes to the Downloads folder unless the user chooses another one.

## Impact

- **Code**: the page and its routes in `photo_curator.py`, the export in `curator/export.py`, who appears after a photo is removed in `curator/coverage.py`, and the loop for several photos at once, which moves from `curator/pipeline.py` to `curator/workers.py`. The rules for crops, how the TOP N is chosen, and the content of exported files stay as they are.
- **Local API**: a new step `finish` for running, stopping and progress. Running `rank` no longer looks for crops.
- **Command line**: the same options and results. `run` still only exports with `--output`, and does that faster.
- **Saved data**: unchanged. Accepted crops and everything that was measured still apply.
- **Speed**: Rank is faster with suggestions for crops switched on. Rank and the search together take about as long as Rank did before.
- **Dependencies, privacy and packaging**: unchanged.
- **Docs**: `README.md`, `docs/index.html`, and the three `READ ME.txt` files.
