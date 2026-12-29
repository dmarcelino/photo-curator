# Proposal

## Why

Processing takes quite some time with large photos, and most of it is spent on decoding them, one after another. Computers have several processor cores, and the app hardly uses them: in a prototype with 36 photos of 40 megapixels, all steps together took 31 seconds with one photo at a time, and 8 seconds with eight.

## What Changes

- Cull, Dedup, Rank and People process several photos at the same time, on the page and in `run`. How many depends on the number of processor cores: half of them, and never more than eight.
- The results stay exactly the same: values, labels, groups, scores, faces, the TOP N and the order of everything that is listed.
- After Stop, the photos that are already being processed are finished and saved. As before, the next run continues with the others.
- The app needs more memory while it works.

Not in this change: a setting for the number of photos at a time, faster exports and thumbnails, smaller copies of the photos, using the graphics processor, and running several steps at the same time.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `photo-analysis`: Several photos are processed at the same time with the same result, and a run that is stopped or killed can have several unfinished photos instead of one.

## Impact

- **Code**: `curator/pipeline.py` (the loops over the photos), `curator/store.py` (use by several threads) and `curator/faces.py` (one photo at a time in the model). The steps in `photo_curator.py` and the command line stay as they are.
- **Saved data**: no change. Measurements from earlier versions are reused, and none has to be repeated.
- **Memory**: in the prototype, the peak rose from 0.8 GB to 1.8 GB with four photos of 40 megapixels at a time, and to 2.9 GB with eight.
- **Tests**: those that stop at an exact photo process one photo at a time. New tests compare both ways.
- **Dependencies**: none added.
- **Docs**: a sentence about speed and memory in `README.md`.
