# Proposal

## Why

A review of the code found single oversights that need no restructuring. Each is small, but together they weaken two promises of the app: that only its own page can use it and that it never writes into a photo folder, and that the user learns when something went wrong. Four of them are already written down as tests that are expected to fail (`tests/test_safety_and_errors.py`, 6 cases). The owner decided to correct the three that a user can see: the check of `Origin`, the cache folder, and what Dedup and Rank say about photos they couldn't read.

## What Changes

Each item says whether a user can see a difference, and what it means for the page and for the command line (`python -m curator run`).

**Three visible corrections**

1. **A request from a page on another port is refused.** Today the app compares only the name of the host in the header `Origin`, so a page that another program serves on this computer, on any port, can use the app. From now on, `Origin` has to be `http://` and one of the addresses that the app accepts in the header `Host`. An `Origin` without a port stays accepted, as today: that is a page on port 80 of this computer, and `SECURITY.md` says what it could do. **BREAKING** for a page on another local port that uses the app's addresses on purpose; none is known. *Command line: not affected, it sends no requests.*
2. **The cache folder is private.** Thumbnails and previews are in `photocurator_thumbs` in the system's temporary folder, which the page creates with the system's default permissions. On Linux, other users of the computer can open it. From now on, the page makes that folder private to the user when it starts, also when it exists already. If the folder belongs to someone else, or can't be made private, the page says so in its log and uses a new private folder for this run, which it removes when it ends. On Windows, nothing changes: the temporary folder is normally in the user's profile there. *Command line: it creates no cache folder and puts nothing in it. `models remove people` deletes the face thumbnails in the usual place, as before, but no longer follows a link there, and leaves a folder of someone else alone. It then says so and ends with exit code 1. On the page,* Delete face data… *is as careful, and says what it left.*
3. **Dedup and Rank name the photos they couldn't read.** Cull and People end with "couldn't read 2 files: a.jpg, b.jpg". Dedup and Rank say that only for photos that were out of reach while the dates were read. A photo that they can't measure is left out without a word. From now on, their status after a run that went to its end names those photos too, in the same words as Cull. *Command line: no change. `run` already names every unreadable photo with its reason in its result, counts them in its message, and ends with exit code 3.*

**Hidden defects, fixed so that the code does what the specs already say**

4. **An export can't write into the folder whose photos it exports.** `api_export` reads the ranked folder, checks the output folder against it, and only then reads the photos. If Rank starts for another folder in between, the photos of the second folder are checked against the first, and can be written into their own folder. The folder, the photos and what is accepted are now read together, and the output folder is checked against that folder. Visible only as the absence of the defect: no new refusal, and the export of the first ranking goes on. *Command line: not affected, it has no session that another request could change.*
5. **A mark made while Cull publishes its list is not lost on the page.** A mark by hand that arrives while Cull builds its last list is saved, but the page then shows the list from before the mark, until the next Cull. A mark and the publishing of Cull's list no longer interleave. Visible only as the absence of the defect. *Command line: not affected, it has no marks to set.*

**Error information that is lost today**

6. **A start or a connection that fails no longer leaves the page on "Stop".** If the app answers a start with an error that is not a refusal (HTTP 500), or the connection is lost while the page starts or follows a step, the script stops without a word: the button says "Stop" for ever, and God Mode never ends. If God Mode can't even ask the app whether the files for People Coverage or the suggestions are there, it doesn't start, and says nothing. From now on, the page says what failed, shows the Start button again, and God Mode stops and says so. Visible. *Command line: not affected.*
7. **The log has the traceback where an error becomes "can't be read".** A measurement, an export of one photo and reading the dates turn any error into a short line. A defect in the app's own code then looks like a damaged photo. These places now log the traceback. Where the RAW preview can't be opened and where the details of a photo (EXIF) can't be read, the app logs instead of staying silent, in one line if the photo is missing or damaged. Not visible on the page. *Command line: its messages on the standard error output are unchanged, because it prints only the message of a log entry, never a traceback.*
8. **Handlers that catch everything are narrowed where the possible errors are known**: resolving the path of a requested picture, and reading and saving the recent folders, catch only errors of the file system and of the content (`OSError`, `ValueError`, and `RecursionError` for a list that is nested too deeply). A path with a name that is too long for the system gets "not found" instead of an error 500. The handler around `load_recents()` in `_allowed_roots` is removed. It was needed for one case: a file that is JSON, but not a list. `load_recents()` now treats that as damaged, which also keeps such a file from stopping every start of a step, and a single text such as `"/"` from letting any photo on the disk be served. On Windows, the handler in `_sd_roots` whose fallback tries all drive letters is removed: the fallback is what the function's own description warns against. Not visible, unless a defect that is hidden today shows up: then as an error in the log instead of an empty answer. *Command line: not affected, none of this code is in `curator/`.*
9. **The description of the request guard is corrected**: it says that the `Referer` is checked, which was never the case.

Not changed: one unreadable photo never ends a run. All other handlers that catch everything stay as they are. No measurement, no version, no saved data, no path or field of the API, no status text of a step other than those in item 3.

## Capabilities

### New Capabilities
- `local-access`: which requests the local app accepts: only those to its own address, and only from its own page. No spec says this today; `SECURITY.md` and tests do.

### Modified Capabilities
- `app-data`: two new requirements say that the cache folder is private to the user, and what the page does if it can't be.
- `photo-analysis`: a new requirement says that Cull, Dedup and Rank on the page name the photos that they couldn't read.
- `step-control`: a new requirement says what the page does when a start or the connection fails.
- `finish-step`: the requirement "God Mode ends in Finish" also covers a start or a connection that failed.

Items 4 and 5 make the code meet requirements that exist (`photo-export`: "Output folder outside the photo folder"; `originals-protection`: "The photo folder is read-only" and "Review decisions are labels"), so they have no delta. Items 7 to 9 change nothing that a spec describes.

## Impact

- **Code, the page's Python** (`photo_curator.py`): `_guard_request`, `api_export`, `api_toggle_status` and `run_cull`, the final status of `run_dedup` and `run_rank`, `run_dates`, `extract_exif`, `_safe_image_path`, `_allowed_roots`, `load_recents`, `save_recent`, `_sd_roots`, and the start of the app.
- **Code, the page's script** (the string `HTML`): `startStep`, `poll` and `godRun`, with a new function for a step that is lost.
- **Code, the core**: `curator/paths.py` (a function that prepares the cache folder, and one that checks whose folder it is), `curator/folders.py` (deleting face thumbnails), `curator/measure.py`, `curator/export.py`, `curator/dates.py`, `curator/images.py` (logging only).
- **API**: no path, method or field changes. A request with an `Origin` on another port now gets 403.
- **Stored data**: no change of format. The cache folder gets other permissions; nothing in it changes.
- **Dependencies**: none added.
- **Documents**: `SECURITY.md` (what the guard checks; the cache folder), `README.md` (one sentence about the cache folder), `ARCHITECTURE.md` (the lock for marks).
- **Tests**: the markers of the 6 cases that are expected to fail are removed, and each other item gets tests (see `tasks.md`).
