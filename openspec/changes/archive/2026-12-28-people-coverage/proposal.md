# Proposal

## Why

The TOP N has the photos with the best scores, so someone who was at the event can be missing from it without any sign. The app now knows who is in which photos, and every photo has a score, also blurry and similar ones. So it can choose photos in a way that everyone appears.

## What Changes

- A new option "People Coverage" for the selection, as a switch in Rank and as `--people-coverage` in `run`. It suits any gathering, for example of family, friends or colleagues. It is off by default, and the TOP N then stays as it is today.
- With it, the selection first shows everyone once, then everyone twice if possible, and fills the other places by score. People in several photos come before people in only one.
- The app measures how sharp each face is. A photo counts for a person only if their face is sharp enough. For someone in several photos without any sharp face, the least blurred one is used and marked. Someone whose only face is blurred is listed as not covered.
- The other places are balanced a little: photos of people who appear less often than average rank slightly higher (`balance_appearances`).
- The page shows which photos were chosen for coverage, and the faces of the people who are not covered, with the reason. `run` reports only numbers.
- Photos that the user marked blurry or removed are never brought back.
- `run` gets `--alike`, which the page already has as a slider.
- Changing "Keep TOP N" updates the photos on the page at once. Until now they only changed with the weights, while an export already used the new number.

Not in this change: curation profiles and settings files, names for people, merging, splitting or excluding people by hand, eyes and expressions, cropping, and an exact solver.

## Capabilities

### New Capabilities

- `people-coverage`: Choosing photos so that everyone appears, what counts as appearing, and reporting who is not covered.

### Modified Capabilities

- `people-recognition`: Running People still changes nothing, but the selection can now use the people if the user switches that on.
- `photo-analysis`: More reasons for a decision, and the TOP N is final early only without People Coverage.
- `command-line`: `run` offers People Coverage and checks before the start that the models are installed.

## Impact

- **Code**: a new module in `curator/` for the selection, a new measurement in `faces.py`, and additions to `pipeline.py`, `decide.py`, `cli.py` and the Rank step in `photo_curator.py`.
- **Local API**: the routes that return the TOP N also return what is covered. Running Rank and changing the weights take the switch and how alike faces must be.
- **Saved data**: no change of the format. Face sharpness is saved as face data, so `models remove people` deletes it too.
- **Privacy**: neither saved run records nor the output of `run` say which photos show the same person.
- **Speed**: with the option, Rank also looks for faces and opens each photo once more for their sharpness. Both are saved and reused.
- **Dependencies**: none added.
- **Docs**: `README.md` and `SECURITY.md`.
