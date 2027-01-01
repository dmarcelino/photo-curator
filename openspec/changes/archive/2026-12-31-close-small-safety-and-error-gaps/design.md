# Design

## Context

See `proposal.md` for the reasons and the list of items. What matters for the approach, in the code as it is:

- **The guard.** `_guard_request` runs before every request. It refuses a `Host` that is not in `_ALLOWED_HOSTS` (`127.0.0.1` and `localhost`, each with the app's port and without one). For `Origin`, it compares only the host name with `127.0.0.1` and `localhost`. Its description mentions a `Referer`, which the code never reads.
- **The cache folder.** `paths.cache_folder()` gives `photocurator_thumbs` in the system's temporary folder. Only the `__main__` block of `photo_curator.py` creates it, with `mkdir(parents=True, exist_ok=True)` and no mode. The subfolder for face thumbnails is created with mode `0o700` when the first one is saved. The tests and the demo put their own function in place of `paths.cache_folder`. `curator.folders.folder_problem` refuses a photo folder that contains the cache folder, for the page and the command line.
- **Unread photos.** `Analysis.problems` collects, per photo, why it couldn't be measured. `_unread()` makes "couldn't read 2 files: a.jpg, b.jpg" of it, without the reasons. Cull calls it for its final status. `run_dedup` and `run_rank` call it once, right after the dates were read and before anything is measured, and use that text at the end. So they name only the photos that were out of reach while the dates were read. With People Coverage, Rank counts the photos in which it couldn't look for faces separately (`_not_searched`).
- **Export.** `api_export` reads `state['rank']['src_folder']`, checks the output folder against it, and then reads the photos and what is accepted under `_ranking_lock`. A start of Rank replaces the folder and the ranking under that lock (`empty()`).
- **Marks.** `show()` in `run_cull` reads the marks from the saved data (`analysis.tiers()`), builds a new list and puts it into the session. `api_toggle_status` finds the photo in the list that is in the session, saves the mark and changes that entry. If the mark arrives between the two halves of `show()`, it is saved but changes the list that `show()` is about to replace.
- **The page's script.** `startStep` posts and reads the answer as JSON, and `poll` asks for the progress every 300 ms. Neither has a `catch`. An answer that is not JSON (the app's own page for an error 500) or a failed request ends the chain: `runningStep` stays set, the button says Stop, and God Mode waits for ever for `godResolve`. `refuseStep` already puts the page back after a refusal and lets God Mode stop.
- **Logging.** The page logs at level INFO with the standard format, so a traceback is printed. The command line prints only the message of each entry from WARNING on (`_Printable` in `curator/cli.py`), so `exc_info=True` changes nothing in its output.

Constraints: Python 3.9; macOS, Windows and Linux; no new dependency; the photo folder is never written to; `curator/paths.py` imports nothing from the app; no test runs the page's script.

## Goals / Non-Goals

**Goals:**
- The 6 cases that are expected to fail in `tests/test_safety_and_errors.py` pass, and their markers are gone.
- A defect in a function that measures leaves its traceback in the page's log.
- The page never stays on "Stop" without a step that it follows.

**Non-Goals:**
- No decision about an `Origin` without a port (see Open Questions).
- No check of `Referer`.
- No review of the other locks, and no change to how the session is kept.
- No cleaning up of old files in the cache folder.
- No change to the other handlers that catch everything: those in `curator/images.py` that return `None` for a photo that can't be decoded, in `curator/dedup.py`, in `make_thumb_file` and the picture functions, in `native_folder_dialog`, and `_ratio` and `_gps_to_deg`.
- No reason next to the names of unread photos on the page. Cull gives none either.
- The command line gets no new output.

## Decisions

### 1. `Origin` is compared with the list for `Host`

`Origin` has to begin with `http://`, and the host and port after it have to be in `_ALLOWED_HOSTS`, both compared in lower case. So there is one list of the addresses that are the app. The app is only served over http, so no other scheme can be its page: without this check, `https://localhost` or `file://` with the app's address would pass.

- *Why not compare the ports of `Origin` and `Host`?* The list also allows a host without a port. A plain comparison of ports would refuse `Origin: http://127.0.0.1`, which works today and which `test_an_origin_with_an_accepted_host` pins.
- *Why not require that `Origin` equals `Host`?* A page opened as `localhost` and a request to `127.0.0.1` are both the app. Refusing that mix is not asked for.
- Unchanged: a request without `Origin` is accepted (the browser sends none for the page itself and its pictures); `null` and every other host are refused.
- `Origin: http://localhost:80` was accepted and is now refused, because `localhost:80` is not in the list. A browser never writes the default port, so no page sends this.
- The description of `_guard_request` is rewritten: it names `Host` and `Origin`, and no `Referer`.
- **Both front ends:** the page only. The command line has no server.

### 2. One function in `curator/paths.py` prepares the cache folder

`paths.prepare_cache_folder()` is called where the folder is created today, in the `__main__` block. It first moves there unchanged (a move), and then gets the new behaviour:

1. Create the folder if it is missing, with mode `0o700`.
2. Look at it without following a link (`os.lstat`). It is usable if it is a real folder and, where the system has user ids, belongs to the current user.
3. If usable, `os.chmod(folder, 0o700)`: `mkdir` with a mode leaves an existing folder as it is, and the mode of a new one depends on the umask.
4. If not usable, or if `chmod` fails: `tempfile.mkdtemp(prefix='photocurator_thumbs_')`, which is new, belongs to the user and is private. The function logs a warning that names both folders and the reason. The module remembers the new folder, and `paths.cache_folder()` returns it on every later call, so that `folder_problem`, the picture functions and `face_folder()` all see the same one. The app removes this folder when it ends (`atexit`). Python skips that when a signal ends the program, and that is how the launchers for macOS and Linux end it (`kill`, SIGTERM; closing the window of a terminal sends SIGHUP). So, only when such a folder is used, both signals end the program in the normal way, unless they are ignored, as with `nohup`.
5. The removal only takes the folder that was made: its path is that of `mkdtemp`, and device and inode have to be those from right after it was made. It doesn't follow links, neither in place of the folder nor in it.
6. A second signal must not end the removal in the middle, and the launcher for Linux sends two. So the first one makes the app ignore SIGTERM and SIGHUP from then on, and the removal ignores Ctrl+C too.
7. The threads that answer requests don't end before the removal, and could put a new file into the folder while it is emptied. So the folder first gets another random name in the temporary folder. A thread that still writes uses the old one and gets an error, which the picture functions handle. Then device and inode are compared again before anything is deleted. If the folder can't get another name, it is deleted where it is. If it is still there afterwards, a warning in the log names it.

- *Why `mkdtemp` and not a fixed second name, such as one with the user's id?* Whoever made the first name can make the second one too. A random name can't be prepared.
- *Why remove the new folder at the end?* It can hold face thumbnails, and `models remove people` in another process looks for them in the usual place only. A new folder per start would also pile up. If the app is killed (SIGKILL) or crashes, the folder stays, and `SECURITY.md` says so.
- *Why another name and not several attempts?* A thread that writes all the time can win each attempt. Under another name, one is enough.
- The thumbnail of a face is saved into the folder `faces`, which is created when it is needed. It is no longer created together with a missing cache folder: that would bring back the folder that was just removed, open to others. So if the system deletes the cache folder while the page runs, thumbnails of faces are missing until the next start, as those of photos already are.
- *Why not refuse to start?* The cache is only for speed, and a folder that someone else made must not keep the user from their photos.
- *Why look without following a link?* `chmod` follows links. A link with the cache folder's name would make the app change the permissions of whatever it points to.
- *Why in `paths.py`?* It decides what `cache_folder()` returns afterwards, and the tests redirect the places there. It imports nothing from the app, so the levels of `ARCHITECTURE.md` stay as they are.
- **Windows:** there are no user ids to compare, and `chmod` only sets the read-only flag. The function creates the folder as before, without a mode: newer versions of Python turn the mode `0o700` into other permissions there. The temporary folder is normally in the user's profile there, which other users can't open.
- **Tests and the demo** replace `paths.cache_folder` and create their own folder. They don't call the new function, except for the tests of the function itself.
- **Deleting the face thumbnails** (`folders.delete_face_thumbnails()`) makes the same check first, `paths.check_own()`: the cache folder and the folder `faces` in it have to be real folders and, where the system has user ids, belong to the user. If not, nothing is deleted there, also if no `faces` is to be seen in it, because the app can't tell what is in there or whose it is. The page adds that to "Not everything could be deleted", and so does the command, which ends with 1 as for every other part that it can't delete. The rest of the face data is deleted. A missing folder is still nothing to delete.
- **Both front ends:** only the page calls `prepare_cache_folder()`. The command line creates no cache folder. For it, `paths.cache_folder()` is the usual place, which `folder_problem` compares with the photo folder and where `models remove people` deletes face thumbnails. While the page uses a new folder, it deletes the face thumbnails there.

### 3. Dedup and Rank ask for the unread photos at the end

Both call `_unread(analysis)` when they build their final status, in place of the text they kept from before the measuring. It contains the photos that were out of reach while the dates were read, as before, and now also those that couldn't be measured.

- In `run_rank`, the text is made after `rank_others()` and before `look_for_people()`. A photo in which Rank only couldn't look for faces was measured, and is counted by `_not_searched()` as today. Made later, it would be named as unreadable too.
- It is added to the status of a run that went to its end: "Done …", and "No images to rank" or "No … images to dedup". The texts of a stopped run stay as they are: the user asked for the stop, and the next run tries the photos again.
- *Why no reason per photo?* Cull names the files and gives no reason, and the decision is "as Cull does". The reason is in the log.
- A Dedup or Rank that builds on a complete Cull doesn't get the photos that Cull couldn't read, so it doesn't name them. Cull did. An exception, as before: with a range of dates, each step reads the dates that aren't known yet, and names the photos that are still out of reach.
- If Rank can't read any photo, its status is "Done · ranked 0 …" as before, now with their names. "No images to rank" is only for a run in which no photo could be selected, for example because of the file type.
- **Both front ends:** the page only. `run` goes through `pipeline.run()`, which gives every unreadable photo the reason `unreadable` with its detail, and the command counts them and ends with 3. No change.

### 4. The export reads the folder, the photos and what is accepted together

`api_export` takes `_ranking_lock` once and reads the ranked folder, the TOP N and the accepted crops and brighter versions. After that, outside the lock, it checks the output folder against that folder. The order of the refusals and their texts stay the same, and no refusal is added: if Rank starts for another folder right after, the export of the first ranking goes on with its own copies.

- *Why not hold the lock during the check?* The check reads the file system, which can be slow on a card, and `ARCHITECTURE.md` says that nothing else is taken or waited for while this lock is held.
- `export_photos()` checks the output folder against the folder it is given once more, as today. That now is the folder of the photos.
- **Both front ends:** the page only. `run` exports what it just selected, in one thread.

### 5. A mark and the publishing of Cull's list take one lock

A new lock, `_marks_lock`, is held by `show()` in `run_cull` from reading the marks to putting the list into the session, and by `api_toggle_status` from finding the photo to the last change of the session. So a mark comes either before the list is read, and is in it, or after it is published, and changes the published one.

- *Why a lock and not reading the marks again after publishing?* Between the second reading and the second publishing there is the same gap.
- *Why not `_ranking_lock` or `_run_lock`?* They protect other things, and `_ranking_lock` must not be held while the saved data is read.
- Order: while `_marks_lock` is held, only the saved data is used (its own lock per query), and no other lock of the page is taken. The workers of Cull never take `_marks_lock`, so nothing waits in a circle.
- Cost: `show()` runs at most twice a second, so a mark waits for at most one list to be built.
- Other marks can take the lock first, and each of them waits for the saved data if another program is writing to it, for up to 10 seconds. That limit is not new: such a mark had to wait before too.
- The existing test joins its thread for up to 5 seconds inside the function it replaced, which now runs under the lock. The request can't finish there any more, so the wait is always used up. It is shortened to a fraction of a second: long enough to show that the mark waits, and the test still checks the published list afterwards.
- **Both front ends:** the page only.

### 6. The page's script: one way back after a failure

- **`startStep`** gets a `catch` between reading the answer and using it, as the start of an export has. It turns a failure into a refusal with the reason "… couldn't be started. Is Photo Curator still running?", in the words of the other messages of this kind, and so into `refuseStep(step, reason, before)`. Not after the whole chain: then a mistake in the script would be reported as a start that failed. `refuseStep` puts back what the page showed, shows the Start button, and lets God Mode stop. In God Mode, the message says that God Mode stopped and in which step.
- **`poll`** gets a `catch` in the same place, and counts failures in a row. After a failure it tries again, after one and then two seconds. After the third in a row it stops, in `loseStep`: it says "The connection to Photo Curator was lost. Is it still running?", clears `runningStep`, shows the Start button, and resolves `godResolve` with God Mode stopped. A successful answer sets the count back.
  - *Why try again?* One request that fails on a slow connection must not end the following of a step that still runs.
  - *Why not go on for ever?* That is today's defect in another form: a page that says "Stop" for an app that is gone.
- **`godRun`** asks the app before its first step whether the files for People Coverage and the suggestions are there, if they are switched on. If that request fails, the page says "God Mode couldn't be started. Is Photo Curator still running?" and starts nothing. Both buttons are as before.
- After a failed start, Rank and Finish ask the app for their photos again, as after any refusal. If the app is gone, they stay empty, and a second message says so. Opening the step again shows them once the app answers.
- After giving up, the page keeps the fields that say which folder has results (`rankedFolder`, `culledFolder`, `peopleFolder`) as `showRunning()` left them, so it claims no results it didn't get. If the step still runs in the app, the next Start gets 409, and the page follows it again: the existing requirement "The page follows the running step".
- After a failed start, `refuseStep` puts those fields back to what they were. If the request did reach the app and only the answer was lost, the step runs there. The next Start then gets 409 as well.
- An answer with 500 that has a reason as JSON is already handled as a refusal (`d.error`), and stays so.
- Not changed: `doStop`, the export, the install and the other requests of the page.
- **Both front ends:** the page only.

### 7. Tracebacks, and logging in place of silence

| Where | Today | From now on |
|---|---|---|
| `measure()` in `curator/measure.py`, the handler around the measuring function | warning with the message | the same warning with `exc_info=True` |
| `export()` inside `export_photos()` in `curator/export.py` | warning with the message | the same warning with `exc_info=True` |
| `_taken()` in `curator/dates.py` | debug with the message | the same, with `exc_info=True`, still at debug: a photo without a readable date is normal |
| `run_dates` | warning with the message | the same warning with `exc_info=True` |
| `open_image_pil()` in `curator/images.py`, the embedded preview that can't be opened | silent | an entry at level info with the path and the error; it goes on to develop the RAW file as today |
| `extract_exif`, the handler around all of it | silent | a warning with the path; it returns what it has, as today. With `exc_info=True`, except for an `OSError`: a missing or damaged photo is expected, and the page asks for the details each time a photo is opened |

- *Why info in `open_image_pil()` and not warning?* The command line prints warnings on the standard error output, and its messages have to stay as they are. The page logs from info on.
- The two inner handlers of `extract_exif` (no Exif part, no GPS part) stay: a photo without them is normal.
- What the user sees is unchanged: the same status, the same reasons in an export's result, the same details of a photo.
- **Both front ends:** the page's log gets the tracebacks. The command line's output is the same, because it prints only the message of an entry.

### 8. Narrower handlers

| Function | Today | From now on |
|---|---|---|
| `_safe_image_path` | any error of `realpath` gives "not found" | `OSError` and `ValueError` (a path with a NUL character), also of `is_file()`, which raises for a name that is longer than the system allows |
| `load_recents` | any error gives an empty list | `OSError`, `ValueError` (which includes text that is not JSON or not UTF-8) and `RecursionError` (JSON that is nested too deeply). JSON that is not a list gives an empty list too, and what isn't text in a list is left out |
| `save_recent` | any error is logged | `OSError` and `ValueError`, logged as today |
| `_allowed_roots`, around `load_recents()` | catches what `load_recents()` already caught, and the `TypeError` for a file with, for example, `null` | removed, because `load_recents()` always returns a list of texts now |
| `_sd_roots`, on Windows | any error makes it try all drive letters | removed: an error goes to the route, and is in the log |

- The handler around `realpath` inside the loop of `_allowed_roots` stays: a folder whose path no file can have, for example with a NUL character, is skipped there.
- *Why does `load_recents()` check what it has read?* A file with `null` or `5` was hidden by the handler in `_allowed_roots`, but already made `save_recent` fail, and with it every start of a step. Without that handler, it would also have made every picture an error 500. A file with only a text, such as `"/"`, was taken for a list of its characters, so `/` was an allowed folder.
- An error of another kind in these places would be a defect. It then gives an error 500 and a traceback in the log, instead of an empty answer that hides it.
- **Both front ends:** the page only. None of this is in `curator/`.

### Earlier decisions

This design replaces no earlier decision. It adds to two that hold:
- "Every export goes to a new folder outside the photo folder" (`read-only-originals-and-export-profiles`): decision 4 makes it hold while Rank starts for another folder.
- The description of `_ranking_lock` in "Starting and ending a step" of `ARCHITECTURE.md` (`one-way-to-start-and-end-a-step`): unchanged. `_marks_lock` is described next to it.

The archived design `shared-analysis-core` moved the saved data out of the temporary folder and left thumbnails there as "quick to make again". That holds; the folder only gets other permissions. So the index of decisions in `ARCHITECTURE.md` needs no change, and the tasks only add the lock to its section about steps.

### Documents

- **`SECURITY.md`**
  - Mitigations, first row: say what is checked. `Host` has to be the app's address, and `Origin`, if there is one, has to be `http://` and the app's address with the app's port or without a port. So another website and a page on another port of this computer are refused, except a page on port 80, which a section of its own describes: what such a page can do (requests without JSON content, such as stopping a step or deleting the face data), and what the browser keeps it from (requests with JSON content, and reading the answers). Not "any cross-site `Origin`", which says less and is not the word for another port.
  - Threat 1: add that a page served by another program on this computer is such a page too.
  - "What the app stores", the row for thumbnails and previews, and the paragraph after the table: on macOS and Linux, the page makes the folder private when it starts. If it can't, it uses another one for that run, removes it when it ends, and the log names it; after a crash, or if it is killed, that folder is left in the temporary folder. On Windows, the app changes no permissions: the folder is in the user's profile, and `chmod` can do little there.
  - Face data, after "Neither can reach these copies": the folder of such a run. **Delete face data…** reaches it during that run, `models remove people` never does. Also that both leave a link or a folder of another user alone.
- **`README.md`**: one sentence where it says that thumbnails are in the temporary folder: private to your user account on macOS and Linux.
- **`ARCHITECTURE.md`**: `_marks_lock` in "Starting and ending a step".

## Risks / Trade-offs

- [A user relies on a page on another local port that calls the app, such as an own tool] → It gets 403 from now on. None is known, the API is for the app's own page only, and this is what the owner decided. `SECURITY.md` says what is accepted.
- [The cache folder belongs to someone else, or is a link] → The app uses a new private folder for the run and says so in its log. Thumbnails are made again, which costs time and nothing else. The other folder is not touched.
- [An existing cache folder is open to others] → `chmod` closes it at the next start of the page. Files in it keep their own permissions, but can't be reached through a private folder. What someone copied before stays copied; `SECURITY.md` doesn't claim otherwise.
- [The fallback folder is left behind after a crash, with face thumbnails in it] → It is private. `SECURITY.md` names it among the copies that the command can't reach, and the system clears its temporary folder.
- [A signal ends the program in the normal way while a fallback folder is used] → Python then first finishes the photos that are being measured or exported, so quitting can take a few seconds longer in that run.
- [`models remove people` runs while the page uses a fallback folder] → It doesn't find those face thumbnails. They go when the page ends, or with **Delete face data…**. Documented.
- [Another user owns a folder with the cache folder's name, and the user has no face thumbnails] → `models remove people` still says each time that it left that folder alone, and ends with 1. It can't tell what is in it, and says so rather than claim that nothing is left.
- [`chmod` on a file system that ignores permissions, such as a temporary folder on FAT] → If it raises, the fallback is used, which is on the same file system and no more private. The app can't do better; the log says what happened.
- [A photo folder that is the temporary folder] → Refused today because it contains the cache folder, and still refused with a fallback folder, which is in the temporary folder too.
- [A mark waits for Cull's list] → At most one list, twice a second. With tens of thousands of photos that can be felt as a short delay of one click.
- [A defect that a broad handler hid shows up as an error 500] → That is the purpose. The tests of the files touched run for each commit, and the whole suite at the end.
- [The removed fallback in `_sd_roots` was reached on some Windows computer] → Then the list of cards fails there with an error in the log, instead of probing all drives. Tests with a simulated Windows run the lines on every system. Only the Windows job of CI asks the real one.
- [Tracebacks make the log long for a folder with many damaged photos] → One traceback per photo and step, only on the page. The status still has the short form.
- [The page gives up on a step that still runs] → After three failed requests in a row. Start then leads back to the running step through the refusal.
- [The script's changes are not run by any test] → They are checked by hand in the demo, as the tasks say, and the page checks of `tests/test_architecture.py` find a syntax error, an unknown address or an unknown id.

## Migration Plan

Nothing to migrate: no data format, no setting. An existing cache folder is made private at the next start of the page. To go back, revert the commits; a cache folder that was made private stays private, which harms nothing.

## Open Questions

- **Should an `Origin` without a port be refused, unless the app itself runs on port 80?** Today it is accepted, a passing test pins that, and this change keeps it and writes it into the spec as today's rule. A browser sends such an `Origin` only for a page on port 80 of this computer, which is not the app's page unless the app runs there. Refusing it would be stricter than what was decided, so it is the owner's question. If the answer is yes, it is a change of its own: one line in the guard, the scenario "Origin without a port" in `local-access`, and that test. Nothing in this change has to be built differently for it.
