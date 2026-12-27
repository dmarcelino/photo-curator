# Design

## Context

See `proposal.md` for the motivation. The code that shapes the approach, as of commit `15eb47f`:

- `photo_curator.py` holds the routes, the Cull, Dedup and Rank workers, one global `state` dict and the whole page as an inline string.
- These places write into the photo folder: `PhotoOrganizer` (moves), `_relocate_for_status` (moves on a tier change), `/api/export` and `/api/export-phonebg`, and the Dedup signature cache, which is written on every run.
- `raw_loader.py` prefers a RAW file's embedded preview and otherwise develops at half size. That is enough for analysis, but can be too small for a 4096 px export.
- Workers already share a pattern of a `state` entry, a thread, `/api/progress/<step>` and `/api/stop/<step>`.
- The Mac bundle runs on Apple's Python 3.9, so new code must run on 3.9.

## Goals / Non-Goals

**Goals:**

- No code path that can write to the photo folder, instead of checks around code that can.
- Export logic that does not depend on Flask, so the later CLI and saved jobs can use it.
- A new JPEG profile needs new values only, no new code.

**Non-Goals:**

- User-editable profile files. They come with the curation profiles.
- Splitting the page or the workers out of `photo_curator.py`.
- Changing which photos are selected. Blurry photos and duplicates are still left out of Rank until album selection is redesigned.
- Checking the hashes of all originals at the end of each run. Tests cover this now, and saved jobs will record hashes later.
- New name or branding, including the upstream landing page in `docs/` and the support section in `README.md`.

## Decisions

### 1. Remove the moving code instead of guarding it

`photo_file_organizer.py`, `_relocate_for_status`, `state['auto']` and the related routes and controls are deleted. A tier change only updates the entry in `state['cull']`, so a photo's path never changes during a session.

*Alternative:* keep the moves behind a setting. Rejected, because a setting can be switched on by mistake and every later feature would have to allow for it.

### 2. A separate `photo_export.py` without Flask

It contains the profiles, the output folder check, the conversion of one photo, and a function that exports a list with callbacks for progress and stopping. `photo_curator.py` only starts it and reports on it. The bundle build already includes every top-level `*.py` file.

### 3. Profiles are frozen dataclass values

| Field | WhatsApp HD | Original files |
|---|---|---|
| `id` | `whatsapp-hd` | `originals` |
| `kind` | `jpeg` | `copy` |
| `long_edge` | 4096 | not used |
| `quality` | 88 | not used |
| `subsampling` | 4:4:4 | not used |

Removing metadata is not a field, because every JPEG profile does it. The page gets the list, with names, descriptions and warnings, from the server.

*Alternative:* YAML files now. Rejected, because that needs a loader, a schema and a dependency for two fixed entries.

### 4. Pillow instead of ImageMagick

Pillow already reads every supported format and can set quality, subsampling and the ICC profile. ImageMagick would add a large dependency to all three bundles.

The ImageMagick command that inspired this profile also gets colours wrong. `-colorspace sRGB` does not convert from the embedded profile, and `-strip` then removes that profile. A Display P3 red of (200, 60, 50) came out as (201, 60, 50) without a profile, while a real conversion gives (217, 42, 39).

### 5. Order of the conversion

1. Open the best source (decision 6) and apply the orientation.
2. Scale 16-bit greyscale to 8 bits. Pillow's own conversion clips it: a mid-grey of 40000 becomes white.
3. Convert from the embedded profile to sRGB with relative colorimetric intent. Without a usable profile, treat the photo as sRGB.
4. Put transparent images on white.
5. Resize with Lanczos, only if the photo is larger than the limit.
6. Move the pixels to an image with empty `info`, then save with only the sRGB profile attached.

Step 6 matters: Pillow copies a JPEG comment from the source image into the new file even when none is passed. A test on the pinned Pillow 11.3 confirmed this. EXIF and XMP were not copied, but later versions may differ, so clearing everything is safer than listing what to drop.

### 6. RAW source for export

`raw_loader.py` gets a separate function for export, so analysis keeps its fast path. It uses the embedded preview if its longest side is at least 98% of the smaller of the profile's limit and the sensor image. The margin is there because LibRaw often reports a few more pixels than the camera's own JPEG. Otherwise it develops the RAW file at full size.

A developed RAW is already upright. A preview without an orientation tag is rotated using the RAW file's own flip value.

### 7. Checking the output folder

Compare file identity (`os.path.samefile`) between the photo folder and the output folder, then each parent of the output folder. This handles symbolic links, and also macOS and Windows treating `Photos` and `photos` as the same folder, which comparing resolved path strings does not.

The check uses the folder that was ranked, not the one last browsed. The parent of the photo folder is allowed, because the export goes into a new subfolder beside it.

### 8. A new folder per export

The export creates `<photo folder> - <profile>` with a `mkdir` that fails if it exists, and tries ` 2`, ` 3` and so on. Each photo is written to a temporary name in that folder, reopened and checked, and then renamed. A copy is compared with its original instead. If nothing was exported, the empty folder is removed.

This replaces today's logic that recognises and deletes earlier exports, so the app no longer deletes any file it did not create in the same run.

*Alternative:* update one folder in place. Rejected, because it needs that deletion logic and can hit files the user edited.

### 9. Export runs as a background step

`POST /api/export` takes `profile`, `output` and `topn`, checks them, saves the ranked list and starts a thread. It answers 400 for invalid input and 409 if an export is running. `/api/progress/export` and `/api/stop/export` follow the existing pattern. Results include the folder, counts, failures with reasons, and notes such as an unreadable colour profile.

The last output folder and profile are remembered in the browser's `localStorage`, so no new settings file is needed.

### 10. Signature cache and the app's own files

Signatures move to the existing cache folder in the system's temporary folder, in one file per photo folder, named after a hash of its resolved path. Losing it only makes the next Dedup slower. SQLite replaces it later.

A photo folder that contains the cache folder or `~/.photo_curator_recents.json` is refused. Otherwise the app would break its own guarantee when someone picks their home folder.

### 11. Manual marks

A tier set by hand is kept in the cache folder too, in one file per photo folder, and Cull uses it instead of the measured tier. Moving a photo to `Blurred/` used to have this effect. A mark belongs to a file name, modification time and size, so a different photo with the same name doesn't inherit it. The Cull status shows how many marks were applied.

*Alternative:* a file in the home folder, which the system never cleans up. Left for when SQLite replaces these files.

### 12. Location as text

The map, `vendor/`, its route and its script are removed, and so is the Google Maps link, which would send the coordinates to Google. The security policy then allows only `'self'`, plus `data:` and `blob:` for images.

## Risks / Trade-offs

- **[Photographers lose the move to `Blurred/`]** → The Original files profile gives them a separate folder of keepers. The release notes name the change.
- **[Adobe RGB photos without an embedded profile look dull]** Some cameras mark Adobe RGB only in EXIF. → Treated as sRGB for now, and documented as a limitation.
- **[HDR photos from HEIC files]** → The standard image is exported and the HDR layer is dropped. Files that describe colour without an ICC profile are treated as sRGB.
- **[A developed RAW looks different from the camera's JPEG]** → Only used when the preview is too small, and noted in the export result.
- **[WhatsApp HD settings are partly a guess]** Reports disagree on the size limit, and WhatsApp compresses again. → They are values in one place. The manual test with real iPhone photos and WhatsApp messages was skipped, so 4096 px and quality 88 are unconfirmed.
- **[Repeated exports use disk space]** → Folder names make them easy to find and delete. The app does not delete them.
- **[The system can clean up its temporary folder, and the manual marks with it]** → Cull then measures the photos again and nothing else is lost. The later database gets a permanent place.
- **[Refusing the home folder surprises someone]** → The message explains why and asks for a more specific folder.

## Migration Plan

No data is converted. Files and folders from earlier versions stay where they are, and `README.md` explains how to move photos back from `Blurred/` and `Duplicates/`. Going back to the earlier version needs no steps, apart from rebuilding the signature cache.
