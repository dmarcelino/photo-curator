# Proposal

## Why

Without a zoom lens, people who matter can end up small in the frame. A closer crop often makes a better photo for an album, but the app can't suggest or export one. It already knows where the faces are, so it can find these photos and suggest a crop that cuts nobody off.

## What Changes

- A new switch "Suggest crops" in Rank, off by default. It finds photos in which the people are far away and suggests a crop that is 1.2 to 1.4 times closer, in the shape of the photo.
- Horizontal photos also get a vertical suggestion if everyone fits. It includes a person right next to the main people if there is room, and otherwise only the main people.
- When in doubt, there is no suggestion: if someone would be cut off, if the app can't find the body of a main person, or if there are no faces.
- The page shows the photo next to its suggestions. **Nothing is cropped until the user accepts a suggestion**, and it can be undone at any time.
- Accepted crops are saved for each photo, like tiers set by hand, and are used by every later export, from the page and from `run`.
- WhatsApp HD exports contain the accepted crop. Original files stay exact copies. The photo folder is only read, as before.
- `run` gets `--suggest-crops`, which says which of the selected photos have a suggestion. It never accepts one.
- Suggestions need people recognition and one more model file (3.8 MB), which finds whole bodies. The new command `python -m curator models install crops` installs it, and `models remove crops` removes it. `doctor` says whether it is installed.

Not in this change: cropping without asking, crops closer than 1.4 times, changing a crop by hand, photos without people, straightening, treating ignored people differently, and judging crops with a language model.

## Capabilities

### New Capabilities

- `crop-suggestions`: Which photos get a suggestion, what a suggestion must keep, how the user accepts and undoes it, and how that is remembered.

### Modified Capabilities

- `photo-export`: WhatsApp HD applies accepted crops, and Original files doesn't.
- `command-line`: `run` can report suggestions and applies accepted crops. New commands install and remove the additional model, and `doctor` reports its state.

## Impact

- **Code**: new modules in `curator/` for finding bodies and for the rules of a crop, and additions to `pipeline.py`, `store.py`, `export.py`, `models.py` and `cli.py`, and to Rank and the large view in `photo_curator.py`.
- **Local API**: new routes for a preview of a crop and for accepting or undoing one. The routes that return the TOP N also return suggestions and accepted crops.
- **Saved data**: a new format, which is upgraded automatically. **An earlier version of the app then refuses to use the data**, as it does for any newer format, and leaves it unchanged.
- **Privacy**: the data folder then also says where people are in some photos. Exports and results don't.
- **Speed**: with the switch on, Rank looks for faces in all photos, unless that was done before, and for bodies only in the photos with distant people.
- **Dependencies**: none added. The pinned OpenCV 4.10 can run the model.
- **Packaging**: the bundles stay the same size, because the model isn't included.
- **Licence**: OpenCV publishes the model, NanoDet, under Apache 2.0.
- **Docs**: `README.md` and `SECURITY.md`.
