# Proposal

## Why

In photos taken towards a window or in the evening, faces can be much darker than everything around them. The app already knows where the faces are, so it can find these photos and suggest a brighter version. In a blind test by the owner, the brighter version was preferred for all 7 photos with really dark faces, and never looked unnatural.

**This change comes after `add-finish-step`**, because it is the second improvement in the step Finish.

## What Changes

- A new switch "Suggest brighter faces" in Finish, off by default. It finds photos whose main faces are really dark, and also much darker than their surroundings.
- For these, it suggests a version in which the dark parts of the whole photo are brighter, by at most one stop. Bright parts stay almost as they are, and colours are not adjusted.
- The page shows the photo next to its brighter version. **Nothing is brightened until the user accepts it**, and it can be undone at any time. It can be combined with a crop.
- Accepted brighter versions are remembered like accepted crops, and used by every later export, from the page and from `run`.
- WhatsApp HD exports contain the accepted brighter version. Original files stay exact copies.
- `run` gets `--suggest-brighter`, which says which of the selected photos have a suggestion. It never accepts one.
- It needs people recognition, and no other model.

Not in this change: brightening without asking, a slider for the strength, general contrast, white balance, photos without faces, and brightening only the face.

## Capabilities

### New Capabilities

- `brightness-suggestions`: Which photos get a brighter version suggested, what it changes, how the user accepts and undoes it, and how that is remembered.

### Modified Capabilities

- `photo-export`: WhatsApp HD applies accepted brighter versions, and Original files doesn't.
- `command-line`: `run` can report these suggestions, and applies accepted ones.

## Impact

- **Code**: a new module in `curator/` for the rule and the correction, and additions to `faces.py`, `pipeline.py`, `store.py`, `export.py` and `cli.py`, and to Finish in `photo_curator.py`.
- **Local API**: new routes for a preview of a brighter version and for accepting or undoing one. The answers with the TOP N also say which photos have one.
- **Saved data**: a new format, which is upgraded automatically. **An earlier version of the app then refuses to use the data**, as it does for any newer format, and leaves it unchanged.
- **Privacy**: the data folder then also says how light faces are in the photos. This belongs to the face data, and `models remove people` deletes it. Exports and results don't have it.
- **Speed**: with the switch on, the first search opens every photo with large enough faces once more. An export takes about one second longer for each brightened photo of 40 megapixels.
- **Dependencies and packaging**: none added. OpenCV, NumPy and Pillow are enough.
- **Docs**: `README.md` and `SECURITY.md`.
