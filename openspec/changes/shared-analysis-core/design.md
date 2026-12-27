# Design

## Context

See `proposal.md` for the motivation. The code that shapes the approach, as of commit `9557a2f`:

- `photo_curator.py` (2184 lines) holds the page, the routes, one global `state` dict and the workers `run_cull`, `run_dedup` and `run_rank`. The workers mix measuring, deciding and display.
- The steps are chained by lists of paths: `cull.sharp_paths` → `dedup.kept_paths` → `rank.scores`. A photo that isn't in the list is gone for the next step.
- A Cull tier follows from two numbers per photo (`region_s` and `q`), the settings, and the median and 70th percentile of the folder. Only the two numbers need the image.
- Dedup compares each photo with the current best photo of every group, so its result depends on the order. It decodes a photo for its signature, its capture time and its sharpness, and for ORB features only when a comparison is borderline.
- Dedup measures sharpness on an image decoded to greyscale, Cull on one converted to greyscale. The values differ slightly (8.7753 and 8.7758 for one test photo).
- The four other modules don't use Flask. The tests use `app.state` in many places.
- `packaging/build.py` copies `*.py` from the top level only, and reads the version from the page's `<title>` in `photo_curator.py`.
- The Mac bundle runs on Apple's Python 3.9.

## Goals / Non-Goals

**Goals:**

- One place that decides, used by the page and the command line.
- Measuring (slow, saved) is separate from deciding (fast, from saved values).
- The standard result doesn't change, and tests prove it.
- M3 and M4 can add measurements and other ways to select without changing the storage or the page.

**Non-Goals:**

- Splitting the page's HTML out of `photo_curator.py`, or changing how it looks.
- Curation profiles, configuration files, new measurements, or fewer decodes per photo in the first run.
- Commands to resume, list or show earlier runs. Running again already continues, and reports come with M6.
- A command line launcher in the bundles. The package is in there and tested, but documented for the source version only.
- Hashing all originals before and after a run. Tests cover that the app doesn't change them.

## Decisions

### 1. A package `curator/`, with `photo_curator.py` as the page

| Module | Content |
|---|---|
| `images.py` | today's `raw_loader.py` |
| `sharpness.py` | the sharpness and quality functions from `photo_curator.py` |
| `dedup.py`, `ranking.py`, `export.py` | today's modules |
| `folders.py` | listing, file types, RAW+JPG pairs, folder checks |
| `store.py` | data folder and SQLite |
| `measure.py` | measuring with reuse |
| `decide.py` | tiers, groups, selection. No file access |
| `pipeline.py` | settings and the three steps |
| `cli.py`, `__main__.py` | command line |

Dependencies point one way: `cli` and `photo_curator` → `pipeline` → `measure` and `decide`. Nothing in the package imports Flask or `photo_curator`. A test imports the package in a new process and checks this.

`photo_curator.py` keeps its name because the launchers start it and the build reads the version there. The package has a neutral name, so that choosing a product name later doesn't change imports.

*Alternative:* a package named `photo_curator`, as in the fork plan. Rejected, because it would clash with the file of the same name, and would have to be renamed with the product.

### 2. First move, then change

The modules are moved in commits without other changes, so Git keeps their history and the existing tests show that nothing broke. Before any worker is changed, a test records today's tiers, groups and TOP N for a generated folder. That test must keep passing unchanged until the end.

### 3. Measurements are stored per photo, step and version

| Step | Values |
|---|---|
| `cull` | region sharpness, quality |
| `dedup` | signature, sharpness, capture time as written in the EXIF data |
| `orb` | features for borderline comparisons, only when they are needed |
| `rank` | the fifteen scores |

Each step has a version number in the code. Changing how a step measures means raising its number, which makes only that step's saved values invalid. A test with fixed expected values fails when the measuring changes, and its message says to raise the number.

The two sharpness values stay separate, because merging them would change today's results.

The capture time is stored as text, because converting it depends on the computer's time zone.

A photo that can't be read gets no entry, so the next run tries it again.

*Alternative:* one row per photo with a column for every value. Rejected, because each new measurement in M4 would need a change of the format, and a partly measured photo would need empty values that look like results.

### 4. Photos are identified by content

The identity of JPEG, HEIC, PNG and other files is the SHA-256 of the whole file. They are read completely for decoding anyway, and hashing runs at about 3 GB/s on the development Mac.

For RAW files it is the SHA-256 of the size and the first, middle and last 1 MB. The app reads only the embedded preview of a RAW file. Reading 1000 files of 30 MB completely from a camera card at 90 MB/s would add more than five minutes. RAW files aren't edited in place except for metadata, so the samples are enough to tell them apart.

The identity is saved with the file's size and modification time, and only calculated again when one of them changes. Size and time are also compared before and after measuring. If they differ, the photo changed in the meantime and nothing is saved.

*Alternative:* path, size and time, like today's signature cache. Rejected, because renaming a photo or moving a folder would lose everything.

### 5. SQLite tables

- `photo`: folder, name, size, modification time, identity. One row per file.
- `measurement`: identity, step, version, values as JSON. Exact copies share a row.
- `mark`: photo row, tier.
- `run`: start, end, outcome, settings and decisions as JSON.

Marks belong to the file and not to the identity, so a mark on one photo doesn't affect an exact copy of it. When a folder is listed and a name is new, it takes over the row of a missing file with the same identity. That is how a mark follows a renamed photo. When a file's identity changes under the same name, its mark is removed.

`PRAGMA user_version` holds the version of the format. Upgrades are functions that run in order, in one transaction. A higher number than the app knows is refused.

### 6. Data folder

| System | Folder |
|---|---|
| macOS | `~/Library/Application Support/Photo Curator` |
| Windows | `%LOCALAPPDATA%\Photo Curator` |
| Linux | `$XDG_DATA_HOME/photo-curator`, or `~/.local/share/photo-curator` |

`PHOTOCURATOR_DATA` overrides it, which the tests and the smoke test need too. The folder is created with permissions for the current user only, and only after the check that it isn't inside the photo folder.

Thumbnails and previews stay in the temporary folder, because they are large and quick to make again. The list of recent folders stays where it is.

### 7. Two programs at once

The database uses write-ahead logging and waits up to 10 seconds for a lock. Each thread has its own connection, and each photo is its own short transaction. If the page and the command line measure the same photo, they write the same values, and the second write replaces the first. No lock on the photo folder is needed, because nothing is written there and each export creates its own folder.

*Alternative:* refuse a second run on the same folder. Rejected, because it needs a lock that stays behind after a crash.

### 8. Tiers, groups and selection are functions of saved values

`decide.py` gets values and settings, and returns for each photo its tier, group and decision with a reason. The reasons are `selected`, `blurry`, `similar`, `other type`, `pair`, `below top` and `unreadable`.

Grouping has two passes:

1. The photos that can be selected, in the order of their names, exactly as today.
2. The photos that are left out. They can join a group or start a new one, but never replace the best photo of a group from the first pass.

With a single pass, a blurry photo could become the best photo of a group for a moment and pull in a sharp photo that would otherwise have its own group.

Borderline comparisons need ORB features, so grouping gets a function that supplies them. It takes them from the database or decodes the photo.

*Alternative:* leave the photos of the second pass ungrouped. Rejected, because M4 has to know that a blurry photo shows the same moment as a selected one.

### 9. The page keeps its three steps

The workers in `photo_curator.py` become short functions that call a step of the pipeline and copy progress and results into `state`. Routes and answers stay the same, so the page's script doesn't change, except for one line: a repeated Cull now ends before the page asks for its progress, and the page then took the empty gallery for one that was already drawn.

The rules for which results a step may use also stay: only a completed Cull or Dedup of the same folder, in the same session, and Dedup must be newer than the last change of a tier. After a restart the user goes through the steps again, which is fast because nothing is measured again. The command line always runs all three.

Rank scores the photos that can be selected first and the others after that. The page shows the TOP N as soon as it is final, while the progress bar continues. The second pass of the grouping is part of this last stage, so it doesn't delay the TOP N either.

### 10. Settings are one dataclass with the defaults

The page's sliders and the command line's options use the same names and defaults. The page's defaults are in its HTML today, so a test compares them with the dataclass. Values outside the page's ranges are refused on the command line.

Settings files are left for M3, because they belong together with the format of the curation profiles.

### 11. Command line

```text
python -m curator run PHOTOS [--output FOLDER] [--profile whatsapp-hd] [--top 50]
    [--strictness 1.0] [--no-adaptive] [--no-rescue] [--similarity 0.8]
    [--type all] [--pairs both] [--weight sharpness=20 ...] [--json]
python -m curator doctor [--json]
```

Leaving out `--output` is the way to try settings without exporting. The first Ctrl-C asks the pipeline to stop, a second one ends the program at once. Control characters in names are escaped in the readable list.

### 12. Damaged data

If SQLite reports that the file isn't a database or is corrupt, the app renames it with the date and time, starts a new one, and reports it on the page or in the terminal. It never deletes the old file, because it may contain manual marks. Any other error, such as a full disk, stops the run with the reason and leaves the file alone.

## Risks / Trade-offs

- **[The first Rank takes longer]** It also scores the photos that were left out. → They come last, so the TOP N is available as early as today. The task list measures the difference.
- **[Results change by accident while code moves]** → The recorded results from decision 2.
- **[Someone changes how a step measures and forgets the version]** → The test with fixed values. It can't notice a new version of OpenCV or Pillow that changes results only slightly. These versions are pinned, and updating them has to raise the numbers.
- **[Two RAW files with the same samples but different content]** → Only possible if they differ in neither the first, middle or last megabyte nor the size. Not realistic for photos from a camera.
- **[Moving a photo folder loses its manual marks]** Measurements follow the content, but marks belong to a file in a folder. → Documented. Marks could follow the folder later if this happens in practice.
- **[The database is on a network drive]** Write-ahead logging doesn't work reliably there. → The usual data folders are local. The documentation of `PHOTOCURATOR_DATA` says that the folder must be too.
- **[The data contains names of folders and photos]** → Only the current user can open the folder, and `SECURITY.md` says what it contains and how to delete it.
- **[The database only grows]** → About 2 KB per photo, and about 10 KB more for photos with ORB features. 50,000 photos stay well under 1 GB. No cleanup for now.

## Migration Plan

Nothing is converted. Signatures from the temporary folder are measured again. Manual marks in the temporary folder are not taken over, because they come from code that was merged on 2026-12-27 and never released.

Going back to the earlier version needs no steps: it ignores the data folder and measures again.

## Measurements

250 generated photos of 12 megapixels, of which 41 are blurry and 41 similar to another. A Mac with Apple silicon, Python 3.9. Median of three runs that each differed by at most 0.2 s.

```bash
python tests/benchmark.py <folder for the photos> --app <folder with the version to time>
```

| Version | Cull | Dedup | Rank | TOP N final after | Everything done after |
|---|---|---|---|---|---|
| Before this change (`9557a2f`) | 5.6 s | 6.7 s | 4.9 s | 17.3 s | 17.3 s |
| Before this change, timed again together with the next two | 5.5 s | 6.5 s | 4.8 s | 16.9 s | 16.9 s |
| After this change, first run | 5.6 s | 6.5 s | 8.3 s | 17.0 s | 20.5 s |
| After this change, second run | 0.0 s | 0.0 s | 0.0 s | 0.1 s | 0.1 s |

The TOP N is final as early as before: 0.1 s later than the old version timed at the same moment, and 0.3 s earlier than its first measurement. The 3.5 s after that go to scoring and grouping the 82 photos that were left out. The saved data takes 480 KB for the 250 photos.
