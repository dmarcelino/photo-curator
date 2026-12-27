# Proposal

## Why

Photo Curator moves originals into subfolders and writes exports and a cache into the photo folder. Later changes will process family albums unattended, so originals must be read-only first. That removes both current exports, so a safe replacement has to arrive in the same change, including a way to make copies that are ready to share on WhatsApp.

## What Changes

- **BREAKING**: "Blurry" and "Duplicate" become labels. The app no longer moves files to `Blurred/` or `Duplicates/`, and the "Move blurry" button and "Auto-move duplicates" setting are removed.
- Tiers that the user sets by hand are remembered for later Cull runs, because files no longer move out of the way.
- **BREAKING**: Nothing is written into the photo folder. The Dedup signature cache moves to the app's own cache folder.
- **BREAKING**: Exports go to an output folder that the user chooses outside the photo folder, instead of to `TOP_N/`. Every export creates a new subfolder, so the app never overwrites or removes files there.
- Exports use an export profile. Two are included:
  - **WhatsApp HD** (default): JPEG, at most 4096 px on the longest side, quality 88, full colour detail, converted to sRGB, without private metadata.
  - **Original files**: exact copies, with a warning that they keep GPS location and other metadata.
- Exports run in the background with progress, can be stopped, and report each photo that failed.
- **BREAKING**: Phone BG selection and export are removed.
- **BREAKING**: The GPS map and the Ko-fi badge are removed, so the page makes no external requests. Coordinates stay visible as text.

## Capabilities

### New Capabilities

- `originals-protection`: What the app guarantees about the user's photo folder, and how review decisions are kept without touching files.
- `photo-export`: Export profiles, the output folder, colour, size and metadata of exported photos, and how exports run and report.
- `offline-operation`: The app works without contacting any external service.

### Modified Capabilities

None. The project has no specs yet.

## Impact

- **Code**: `photo_curator.py` (page, routes, Cull and Dedup workers), `photo_dedup_batch.py` (cache location), `raw_loader.py` (full-size decoding), and a new export module.
- **Removed**: `photo_file_organizer.py`, `vendor/` (MapLibre), and `photo_ranking_engine.py`, which nothing uses and which contains its own overwriting export.
- **Local API**: `/api/move-blurry`, `/api/set-auto`, `/api/toggle-phonebg`, `/api/export-phonebg` and `/vendor/*` are removed. `/api/export` changes its input and starts a background job.
- **Tests**: `test_file_moves.py` and `test_export.py` are largely rewritten, because they describe the behaviour being removed.
- **Packaging and docs**: bundle build, bundle smoke test, `README.md`, `SECURITY.md` and the bundled read-me files.
- **Dependencies**: none added.
- **Existing users**: photos already in `Blurred/`, `Duplicates/`, `TOP_N/` or `PhoneBG/` stay where they are.
