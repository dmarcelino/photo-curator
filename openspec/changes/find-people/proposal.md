# Proposal

## Why

A family album should show everyone who was there, but the app doesn't know who is in a photo. It first has to find the faces and tell people apart, and the user has to see how well that works before a selection depends on it.

## What Changes

- A new "People" view on the page finds the faces in all readable photos of a folder, also in blurry photos and duplicates, and shows one row of faces per person.
- People stay anonymous. The app doesn't guess names, ages or relationships, and doesn't connect people across folders.
- When in doubt, the app shows one person as two instead of merging two people. A slider changes how alike two faces must be, with an immediate result.
- People recognition is optional and needs two model files (39 MB): YuNet finds faces, SFace tells them apart. The new command `python -m curator models install people` downloads and checks them. The app never downloads anything by itself.
- `python -m curator models remove people` deletes the model files and all face data, and keeps everything else, such as manual marks.
- `doctor` says whether people recognition is installed.
- The models can be replaced by others without changing the grouping, the page or the saved data.

Cull, Dedup, Rank, God Mode, `run` and the TOP N stay the same, with or without the models.

Not in this change: choosing photos so that everyone appears, curation profiles, merging or splitting people by hand, names for people, and people recognition in `run`.

## Capabilities

### New Capabilities

- `people-recognition`: Finding faces, grouping them into anonymous people, showing them, and what happens with the face data.

### Modified Capabilities

- `offline-operation`: Installing a model is the only thing that contacts another host, and only when the user runs that command.
- `command-line`: New commands to install and remove people recognition, and `doctor` reports its state.

## Impact

- **Code**: new modules in `curator/` for the models, the faces and the grouping. Additions to measuring, the saved data and the command line, and a fourth tab in `photo_curator.py`.
- **Local API**: `people` becomes a step for the existing run, stop and progress routes. New routes return the people and a face thumbnail.
- **Saved data**: no change of the format. Face data is saved like other measurements.
- **Privacy**: the data folder then contains face data, which is sensitive. `SECURITY.md` explains what it is and how to delete it.
- **Dependencies**: none added. The pinned OpenCV 4.10 can run both models.
- **Packaging**: the bundles stay the same size, because the models aren't included. The page can't install them, so for now this is for users of the command line.
- **Licences**: OpenCV publishes YuNet under MIT and SFace under Apache 2.0. SFace's training data isn't documented there, so including it in the bundles needs a separate decision.
