# Proposal

## Why

A memory card often has photos of several sessions, such as a lunch and a dinner on the same day, or trips months apart. Photo Curator always works on the whole folder. So the user waits for photos they don't want, the TOP N mixes the sessions, and People Coverage gives places to guests of another event.

## What Changes

- Cull gets a slider with two handles for the start and the end of a period. It appears after the user chooses a folder, as soon as the app has read when the photos were taken, and before anything is measured.
- The slider has one stop for each **session**. A new session starts after more than two hours without a photo. So two sessions on one day can be separated, and a party past midnight stays in one piece.
- Two fields show the exact start and end, and the user can type other times there. The page says how many photos are in the range, and how many have no date.
- **Photos outside the range are skipped completely**: they are not measured, grouped, scored, searched for people or selected. The result is the same as for a folder that has only the photos in the range.
- The rule that every photo in the folder is measured becomes: every photo **in the range**. Without a range, nothing changes.
- Photos without a date belong to the full range, and are left out as soon as the user narrows it.
- Dedup, Rank and People use the range that Cull used. If the user moves the slider afterwards, they say so and ask to run Cull again. Without a Cull, they use the slider.
- `run` gets `--from` and `--to`, with a date or a date and a time. Photos outside the range are listed with their own reason.

Not in this change: reading subfolders, so the slider covers the one folder that was chosen. Also not: remembering the range after a restart, choosing several separate periods, correcting a wrong camera clock, and a filter by date in the galleries.

## Capabilities

### New Capabilities

- `date-range`: Choosing a period of time, how photos are grouped into sessions for it, which photos belong to a range, and which steps follow it.

### Modified Capabilities

- `photo-analysis`: Every photo in the range is measured, instead of every photo in the folder. A photo outside the range has its own reason.
- `people-recognition`: People looks for faces in the photos in the range.
- `people-coverage`: It uses the people in the range, and is complete once the photos in the range are processed.
- `command-line`: `run` offers the range.

## Impact

- **Code**: a new module in `curator/` for dates and ranges; `pipeline.py`, `decide.py` and `cli.py`; and the steps, the local API and the page in `photo_curator.py`.
- **Local API**: a new address for the dates of a folder, and two more values when a step is started.
- **Saved data**: no change of the database. Dates are only kept in memory. The records of `run` also have the range.
- **Dependencies**: none.
- **Docs**: `README.md`, and `CHECKSUMS.txt`.
