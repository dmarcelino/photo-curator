# Proposal

## Why

In photos taken towards a window or in the evening, faces can be much darker than everything around them. The app already knows where the faces are, so it can find these photos and suggest a brighter version. In a blind test by the owner, the brighter version was preferred for all 7 photos with really dark faces, and never looked unnatural. In two more with photos further down the ranking, it was preferred for 6 of 10 and 4 of 10, so whether it helps is partly a matter of taste. That is why the app only suggests it, and lets the user choose between a small and a larger correction. See `design.md`.

**This change comes after `add-finish-step` and `include-small-models`**: it is the second improvement in the step Finish, and the model that finds faces is part of the app.

## What Changes

- A new switch "Suggest brighter faces" in Finish, off by default. It finds photos whose main faces are really dark, and also much darker than their surroundings.
- For these, it suggests two versions in which the dark parts of the whole photo are brighter: "Brighter" by at most one stop, and "A little brighter" by half of that. Bright parts stay almost as they are, and colours are not adjusted.
- Finish marks these photos with "Dark faces". The page shows one large picture, in which the user switches between the versions, and sees the photo as it is while they hold the picture or the space bar. **Nothing is brightened until the user accepts it**, and it can be undone at any time. It can be combined with a crop.
- If the user keeps a photo as it is, the app remembers that and no longer suggests a brighter version for it.
- Accepted brighter versions are remembered like accepted crops, and used by every later export, from the page and from `run`.
- WhatsApp HD exports contain the accepted brighter version. Original files stay exact copies.
- **Finish and `run` only look for improvements in the photos of the TOP N**, for crops as well as for brighter versions, and no longer in the whole folder. If the TOP N gets other photos later, Finish says that they have not been searched, and only looks at those.
- While Finish looks for improvements, the time that is left is estimated from the photos that are really left, and from how long the last ones took.
- `run` gets `--suggest-brighter`, which says which of the selected photos have a suggestion. It never accepts one.
- Nothing has to be installed. It uses the included model that finds faces, and not people recognition.

Not in this change: brightening without asking, a slider for the strength, general contrast, white balance, photos without faces, and brightening only the face.

## Capabilities

### New Capabilities

- `brightness-suggestions`: Which photos get a brighter version suggested, what it changes, how the user accepts and undoes it, and how that is remembered.

### Modified Capabilities

- `finish-step`: Finish looks for improvements only in the TOP N, and says how long that still takes.
- `photo-export`: WhatsApp HD applies accepted brighter versions, and Original files doesn't.
- `command-line`: `run` can report these suggestions, applies accepted ones, and only looks for suggestions in the photos that it selected. `models remove crops` also deletes what was measured for them.

## Impact

- **Code**: a new module in `curator/` for the rule and the correction, and additions to `faces.py`, `pipeline.py`, `store.py`, `export.py` and `cli.py`, and to Finish in `photo_curator.py`.
- **Local API**: new routes for a preview of a brighter version and for accepting or undoing one. The answers with the TOP N also say which photos have one.
- **Saved data**: a new format, which is upgraded automatically. **An earlier version of the app then refuses to use the data**, as it does for any newer format, and leaves it unchanged.
- **Privacy**: the data folder then also says how light faces are in the photos. This belongs to the face data, and `models remove people` deletes it, as does `models remove crops`. Exports and results don't have it.
- **Speed**: with the switch on, the first search opens every photo of the TOP N with large enough faces once more. Because the other photos are not searched any more, the search for crops is faster than before, too. An export takes about half a second longer for each brightened photo of 40 megapixels.
- **Dependencies and packaging**: none added. OpenCV, NumPy and Pillow are enough.
- **Docs**: `README.md` and `SECURITY.md`.
