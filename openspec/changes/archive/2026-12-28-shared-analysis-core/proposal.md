# Proposal

## Why

Cull and Dedup drop photos before Rank sees them, so a later album profile could never choose the only photo of someone if it is blurry or similar to another. Results also exist only in the memory of the page, so every restart measures everything again, and nothing can run without the browser. Profiles, people coverage and unattended runs all need this solved first.

## What Changes

- Every readable photo is measured and scored, including blurry photos and duplicates. "Blurry" and "similar to another photo" become labels that the selection takes into account, instead of filters between the steps.
- The standard TOP N stays the same as today: no blurry photos, and one photo per group of similar ones.
- Measurements are saved permanently and reused. Another run on the same photos, also with other settings or after a restart, doesn't decode them again. An interrupted run continues where it stopped.
- Tiers that the user sets by hand move from the system's temporary folder to permanent storage, and they survive renaming a photo.
- A new command line, `python -m curator`, with two commands:
  - `run`: analyse a folder, select the TOP N and optionally export it, without any questions.
  - `doctor`: check that the app can work on this computer.
- The page and the command line use the same code, settings and saved measurements.
- The first Rank of a folder takes longer, because it also scores the photos that were left out. The TOP N is final before that part starts.

The page keeps its three steps and its look.

## Capabilities

### New Capabilities

- `photo-analysis`: How photos are measured, labelled, grouped and selected, and when saved measurements are reused.
- `app-data`: Where the app permanently keeps its own data, and what happens when that data is damaged, too new or used by two programs at once.
- `command-line`: Running the app from a terminal or script, with its options, output and exit codes.

### Modified Capabilities

- `originals-protection`: Photos that are labelled blurry or duplicate keep their scores. Manual marks also survive renaming a photo and cleaning the temporary folder. The folders that the app refuses now include its permanent data folder.

## Impact

- **Code**: a new package `curator/` without Flask, which takes over the workers from `photo_curator.py` and the existing modules `raw_loader.py`, `photo_dedup_batch.py`, `photo_ranking_v3.py` and `photo_export.py`. `photo_curator.py` keeps the page and its routes, and stays the file that the launchers start.
- **Local API**: no routes added or removed.
- **Tests**: imports change, and new tests cover saved measurements, labels and the command line. The existing tests for the page's behaviour stay.
- **Packaging**: the bundle build copies only top-level files today, so it has to include the package. The smoke test also runs the command line.
- **Docs**: `README.md`, `SECURITY.md` and the bundled read-me files.
- **Dependencies**: none added. SQLite and argparse are part of Python, also in the Python 3.9 that the Mac bundle uses.
- **Existing users**: signatures and manual marks in the temporary folder are not taken over. No release has contained the marks.
