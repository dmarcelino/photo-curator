# Proposal

## Why

People Coverage treats everyone it recognises as equally important. At a restaurant or in a busy street, other guests and passers-by are photographed too, and each of them can take a place in the TOP N or appear as "not covered". The user knows who matters, but can't tell the app.

## What Changes

- In the People view, the user can ignore a person with one click, and undo it. This works for people in several photos and for those in only one.
- People Coverage then acts as if ignored people had not been recognised: it never chooses a photo for them, and they are not reported as not covered. Photos that show them are not excluded. They can still be selected for their score or for someone else.
- Ignored people move to their own section in the People view when it is loaded the next time. How faces are grouped doesn't change.
- A person is ignored only as long as every face in their row was ignored. If a face that wasn't ignored joins the row, because of the slider or a new photo, the person counts again, and the row says how many of its faces are ignored.
- What is ignored is saved for each photo folder. It survives a restart, and `run` uses it too.
- The page and `run` say how many people are ignored. Rank also shows a face of each.
- `models remove people` also deletes what is ignored, because it says something about faces.

Not in this change: ignoring several people at once, ignoring people from Rank, ignoring on the command line, a setting for how often everyone should appear, names for people, merging or splitting people by hand, and recognising ignored people in other folders.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `people-recognition`: People can be ignored in the People view, when they count again, and what is saved and deleted.
- `people-coverage`: Ignored people get no places, and are counted separately.
- `command-line`: `run` uses what was ignored on the page and reports the number. `models remove people` deletes it too.

## Impact

- **Code**: `curator/store.py`, `people.py`, `coverage.py`, `pipeline.py` and `cli.py`, and the People view and Rank in `photo_curator.py`.
- **Local API**: a new route to ignore faces and to undo it. `/api/people` also returns the ignored people, and the routes that return the TOP N also return a face of each ignored person.
- **Output of `run`**: `people` in the JSON document gets the number `ignored`. `found` includes these people, so it is the sum of the other three numbers.
- **Saved data**: a new format, which is upgraded automatically. **An earlier version of the app then refuses to use the data**, as it does for any newer format, and leaves it unchanged.
- **Privacy**: which faces are ignored stays in the data folder. Results and run records only have the number.
- **Dependencies**: none added.
- **Docs**: `README.md` and `SECURITY.md`.
