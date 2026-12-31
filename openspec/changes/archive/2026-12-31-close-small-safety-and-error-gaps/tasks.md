# Tasks

Each group is one item of the proposal and one commit, or two where code is moved first: a move is a commit of its own and changes no logic. A commit that fixes a bug has its failing test in it. Four bugs have that test already, marked as expected to fail in `tests/test_safety_and_errors.py` (6 cases): the group that fixes one removes its marker. For the other items, the failing test is written first, seen to fail, and then the fix is made.

For each commit, run the test files it touches, with the command of `AGENTS.md`. The linter and `tests/test_architecture.py` are quick and can run as often as needed. **The whole suite runs once, in 11.1, on the last commit.** The spec is updated when the change is archived.

No test runs the page's script. A change of the script (group 8) is therefore verified in two ways: the page checks of `tests/test_architecture.py` (`test_the_script_parses`, `test_every_address_in_the_script_is_a_route`, `test_every_id_in_the_script_exists`), and by hand in the demo (`.venv/bin/python tests/demo.py`, which prints its address) in a browser. The demo uses generated photos only. The pull request lists what was checked by hand.

## 1. The guard also refuses an `Origin` on another port

- [x] 1.1 Remove the marker `xfail` of `test_an_origin_on_another_port_is_refused` in `tests/test_safety_and_errors.py` (2 cases). Verify that both cases fail now, with 200 where 403 is expected
- [x] 1.2 In `_guard_request`, compare the host and port of `Origin` with `_ALLOWED_HOSTS` (design, decision 1), and rewrite its description: `Host` and `Origin`, no `Referer`. Verify that `tests/test_safety_and_errors.py::test_an_origin_on_another_port_is_refused` and `::test_an_origin_with_an_accepted_host` pass (the second one unchanged: an `Origin` without a port stays accepted)
- [x] 1.3 In `tests/test_access_guard.py::test_origin`, write the app's port from `app.PORT` instead of the number 5014, and add the cases `http://localhost:80` (403) and `HTTP://LOCALHOST:{port}` (200). Verify that `tests/test_access_guard.py` passes, and that the tests with another site in `Origin` in `tests/test_models.py`, `tests/test_people_page.py`, `tests/test_brighter_page.py` and `tests/test_date_range_page.py` pass unchanged
- [x] 1.4 Update `SECURITY.md`: the first row of the mitigations and threat 1 (design, "Documents"). Verify by reading that it says what is accepted: the app's address in `Host`, and in `Origin` the app's address with the app's port or without a port
- [x] 1.5 Commit. Verify that the commit touches only `photo_curator.py`, the two test files and `SECURITY.md`

## 2. The cache folder is private

- [x] 2.1 **Move.** Add `prepare_cache_folder()` to `curator/paths.py` with exactly what the `__main__` block of `photo_curator.py` does today (create the folder and its parents, no error if it exists), and call it from there. Verify that `tests/test_architecture.py` passes (`paths` still imports nothing from the app, and the levels are as in `ARCHITECTURE.md`), and commit the move alone
- [x] 2.2 Write the tests first, in `tests/test_images.py` or a new `tests/test_paths.py`, each with its own temporary folder in place of `tempfile.gettempdir()`. Leave out the checks of permissions on Windows, as `tests/test_people_page.py` does for the face folder. (a) a new folder has mode `0o700`; (b) an existing folder with mode `0o755` has `0o700` afterwards, and a file in it is still there; (c) with `os.getuid` replaced so that the folder belongs to another user id: the folder and its mode are unchanged, `paths.cache_folder()` returns another folder with mode `0o700` on every later call, `paths.face_folder()` is in it, a warning names both folders, and `folder_problem()` refuses a photo folder that contains the new one; (d) a symbolic link with the folder's name: its target's mode is unchanged, and another folder is used; (e) a file with the folder's name: another folder is used; (f) `chmod` raises `OSError`: another folder is used; (g) on a system without user ids (`os.getuid` missing, simulated): the folder is created and no permission is changed; (h) at the end, the new folder is removed with its content, but not what a link in it points to, nor a folder or a link that someone else has put in its place; (i) a program of its own that ends, or gets SIGTERM, SIGHUP or SIGINT, removes it. Verify that all but (g) fail before 2.3
- [x] 2.3 Give `prepare_cache_folder()` the behaviour of the design, decision 2, including the removal of a fallback folder when the app ends, also by a signal. Each test restores what the module remembers, so that no other test gets a fallback folder. Verify that the tests of 2.2 pass, and `tests/test_originals.py`, `tests/test_people_page.py` and `tests/test_models.py` unchanged
- [x] 2.4 Check that a bundle starts as before: `copy_app()` in `packaging/build.py` copies `curator/paths.py` already, and the launchers start `photo_curator.py` by name, so its `__main__` block runs. Verify by reading both, and by starting `.venv/bin/python photo_curator.py` once with `PHOTOCURATOR_DATA` and `TMPDIR` set to folders in `.scratch/`: the cache folder there has mode `0o700`, and a thumbnail is served
- [x] 2.5 Update `SECURITY.md` ("What the app stores", the paragraph after the table, and the copies that the command can't reach) and one sentence of `README.md` (design, "Documents"). Verify by reading that `SECURITY.md` says that permissions are not changed on Windows and why, and names the folder that can be left after a crash
- [x] 2.6 Commit the change apart from the move of 2.1

## 3. Dedup and Rank name the photos they couldn't read

- [x] 3.1 Remove the marker `xfail` of `test_a_damaged_photo_is_named` in `tests/test_safety_and_errors.py` (2 cases). Verify that both fail now
- [x] 3.2 Add tests for the other scenarios of the requirement in `specs/photo-analysis/spec.md`, in the same file: more than three unread photos in Dedup ("5 files", three names, "and 2 more"); a Rank that can read no photo names them after "Done · ranked 0"; one that finds none of the selected file type names them after "No … images to rank"; after a complete Cull that named `broken.jpg`, the status of Rank doesn't; with People Coverage and the fake model, a photo in which only the faces can't be looked for is counted by "couldn't look for faces in" and not named as unreadable. Verify that the first three fail before 3.3
- [x] 3.3 In `run_dedup` and `run_rank`, make the text with `_unread(analysis)` for the final status at the end, in `run_rank` before `look_for_people()` (design, decision 3). Leave the texts of a stopped run. Verify that the tests of 3.1 and 3.2 pass, that `tests/test_date_range_page.py` passes unchanged (a photo out of reach while the dates are read is still named), and that `tests/test_answers.py` and `tests/test_recorded_results.py` pass unchanged
- [x] 3.4 Check that the command line is unchanged. Verify that `tests/test_cli.py::test_an_unreadable_photo` and `tests/test_date_range_run.py` pass without a change
- [x] 3.5 Commit

## 4. An export can't write into the folder whose photos it exports

- [x] 4.1 Remove the marker `xfail` of `test_an_export_while_another_folder_is_ranked` in `tests/test_safety_and_errors.py`. Verify that it fails now
- [x] 4.2 In `api_export`, read the ranked folder, the TOP N and what is accepted under `_ranking_lock`, and check the output folder against that folder afterwards, outside the lock, with the refusals in the same order and words (design, decision 4). Verify that the test of 4.1 passes, and `tests/test_export.py`, `tests/test_originals.py`, `tests/test_finish_step.py`, `tests/test_start_of_rank.py` and `tests/test_answers.py` unchanged
- [x] 4.3 Commit

## 5. A mark and the publishing of Cull's list don't interleave

- [x] 5.1 Remove the marker `xfail` of `test_a_mark_during_the_last_refresh_of_cull` in `tests/test_safety_and_errors.py`. Verify that it fails now. In the same test, shorten the wait for the thread inside the replaced function from 5 seconds to a fraction of a second, and correct its comment: after the fix the request waits for Cull there, so the wait is always used up
- [x] 5.2 Add `_marks_lock`, held in `show()` of `run_cull` and in `api_toggle_status` (design, decision 5). Verify that the test of 5.1 passes in well under 5 seconds, and `tests/test_marks.py`, `tests/test_start_and_end.py` and `tests/test_people_coverage_page.py` unchanged
- [x] 5.3 Describe `_marks_lock` in "Starting and ending a step" of `ARCHITECTURE.md`: what it is held for, and that no other lock of the page is taken while it is held. Verify that `tests/test_architecture.py` passes
- [x] 5.4 Commit

## 6. Tracebacks where an error becomes "can't be read"

- [x] 6.1 Write the tests first, with `caplog`: (a) in `tests/test_measure.py`, a measuring function that raises `KeyError` gives the problem "unreadable" as today, and one log entry of `curator.measure` that has the exception (`exc_info`); (b) in `tests/test_export.py`, a photo whose conversion raises is in `failed` with its reason as today, and the entry of `curator.export` has the exception; (c) in `tests/test_dates.py`, a reader that raises gives no date as today, and the entry of `curator.dates` at level debug has the exception; (d) in `tests/test_date_range_page.py`, a `dates.read` that raises gives the same `error` in the answer as today, and the entry has the exception; (e) in `tests/test_images.py`, a RAW file from `tests/fake_raw.py` whose preview can't be opened is still opened by developing it, and `curator.images` has an entry at level info that names the file; (f) in `tests/test_access_guard.py` or `tests/test_images.py`, `/api/exif` for a photo whose EXIF reading raises answers 200 with what was read before, and the log has a warning with the exception. Verify that the log part of each fails before 6.2
- [x] 6.2 Add `exc_info=True` in `measure()`, in `export()` inside `export_photos()`, in `_taken()` and in `run_dates`; log in `open_image_pil()` and in the outer handler of `extract_exif` (design, decision 7, with the levels of its table). Verify that the tests of 6.1 pass
- [x] 6.3 Check that the command line prints the same. Add to `tests/test_cli.py` that a `run` with a photo whose measuring raises has no "Traceback" on the standard error output, and the same message as before. Verify that it passes before and after 6.2, and that `tests/test_cli.py::test_messages_from_the_modules_are_escaped` passes unchanged
- [x] 6.4 Commit. Verify that no measuring formula and no version in `measure.VERSIONS` changed: `tests/test_measure.py` and `tests/test_recorded_results.py` pass unchanged

## 7. Narrower handlers

- [x] 7.1 Write the tests first, in `tests/test_access_guard.py`: (a) a path with a NUL character gets 404 from `/api/image`, `/api/thumb` and `/api/exif`, before and after; (b) a recents file that is not JSON, one that is not UTF-8, one that can't be read and a missing one give an empty list from `load_recents()`, a working `/api/shortcuts` and pictures, before and after; one with JSON that is not a list of texts does so only after, and lets a step start; (c) a recents file that can't be written doesn't keep a step from starting, before and after; (d) an error of another kind in `realpath` (replaced by a function that raises `RuntimeError`) is no longer turned into 404: the test client raises it. Verify that (a) and (c) pass before 7.2, (b) except for JSON that is not a list of texts, and that (d) fails
- [x] 7.2 Narrow `_safe_image_path`, `load_recents` and `save_recent` to `OSError` and `ValueError`, let `load_recents()` return only a list of texts, and remove the handler around it in `_allowed_roots` (design, decision 8). Verify that the tests of 7.1 pass, and `tests/test_access_guard.py` and `tests/test_answers.py` otherwise unchanged
- [x] 7.3 In `_sd_roots`, remove the handler whose fallback tries all drive letters. Add tests with a simulated Windows, which run on every system: only removable and fixed drives are returned, and an error is reported instead of trying all letters. Add one that runs on Windows only (`skipif` elsewhere): `_sd_roots()` has the drive of the system. The pull request says that only the Windows job of CI asks the real Windows
- [x] 7.4 Commit

## 8. The page says when a start or the connection failed

- [x] 8.1 See the defect first, in the demo on the code before this group, in a browser with its network panel: (a) block the address `/api/run/cull` (or stop the demo) and press Start: note that the button stays on "Stop"; (b) start God Mode in the same way: note that its button stays on "Stop God Mode"; (c) start Cull, then stop the demo while it runs: note the same. Verify by writing down what was seen for (a) to (c)
- [x] 8.2 Give `startStep` a `catch` that calls `refuseStep` with a reason, and `poll` a `catch` that tries again and gives up after three failures in a row (design, decision 6). Verify that `tests/test_architecture.py` passes: the script parses, its addresses are routes and its ids exist. Nothing else protects the script
- [x] 8.3 By hand in the demo, after restarting it: (a) with `/api/run/cull` blocked, Start shows the message that the step couldn't be started, the button says Start, and the gallery shows what it showed before; unblocked, Start works; (b) the same in God Mode: it says that God Mode stopped and in which step, "God Mode · Run All" and Start can be pressed again, and no "complete" message appears; (c) with an answer 500 without JSON for `/api/run/dedup` (replaced in the browser's tools): as (a); (d) Cull runs and the demo is stopped: after a few seconds the page says that the connection was lost and the button says Start, and it doesn't show "Done"; (e) the same during God Mode: it stops and says so; (f) Cull runs, the requests to `/api/progress/cull` are blocked for one or two of them and allowed again: the page goes on and says nothing; (g) the page gave up as in (d), but with the requests only blocked and the step still running: after unblocking, Start gets the refusal and the page follows the running step with its Stop button; (h) a normal God Mode ends in Finish as before, and a step refused with 409 or 400 behaves as before. Verify by listing (a) to (h) with what was seen in the pull request
- [x] 8.4 Commit. Verify that the commit touches only `photo_curator.py`

## 9. The whole change

- [x] 9.1 Check that every expected failure of this change is gone: `tests/test_safety_and_errors.py` has no marker `xfail` and no import that only the markers needed, and all its cases pass. The markers in `tests/test_earlier_results.py` and `tests/test_invalid_requests.py` belong to other work and stay
- [x] 9.2 Check the documents against the code: `SECURITY.md` says what the guard checks and what holds for the cache folder on each system; `README.md` has its sentence; `ARCHITECTURE.md` has `_marks_lock`, and its index of decisions is unchanged because no earlier decision is replaced. Verify that `tests/test_architecture.py` passes (the paths in `AGENTS.md`, the levels)
- [x] 9.3 Check that the files have no personal name, address, home path or host name, also in tests and messages. Verify by reading the diff of the branch

## 10. By hand in the demo, for the changes of the page's Python

- [x] 10.1 In the demo: (a) add a file that is no photo under a photo name to a copy of the demo's photos in `.scratch/`, run Dedup alone and Rank alone for it: each status names it after "Done"; (b) run God Mode for the demo's photos, mark a photo by hand in Cull and export from Finish: all as before; (c) open the details of a photo: the date, the camera and the settings are shown as before. Verify by listing what was seen in the pull request

## 11. Finish

- [x] 11.1 Run all tests once, on the last commit, and the linter. Verify that both pass, and note the number of passed, skipped and expected-to-fail tests in the pull request
- [x] 11.2 Write in the pull request: per item, whether a user can see a difference; what was seen in 8.1, 8.3 and 10.1; that only the Windows job asks the real Windows for its drives; and the open question about an `Origin` without a port, which this change leaves as it is. (Archived before the pull request is opened: its text is written in that later step.)

## 12. Corrections after the review

Each with its failing test first, except for the page's script, which was looked at in the demo before and after.

- [x] 12.1 The removal of a new cache folder ends also after a second signal, and while threads still write (design, decision 2, points 6 and 7). Verify with programs of their own in `tests/test_paths.py`, and that the log names a folder that stays
- [x] 12.2 The thumbnails of faces are only deleted in a real folder of the user, by the page and by `models remove people`. Verify in `tests/test_paths.py` with links and with another user id, and in `tests/test_models.py` what the command prints and that it ends with 1; the test of the ordinary case passes unchanged
- [x] 12.3 The guard refuses an `Origin` that doesn't begin with `http://`, and still accepts one without a port. Verify in `tests/test_access_guard.py::test_origin`. `SECURITY.md` and the spec say what a page on port 80 can do; checked by sending such requests to the app
- [x] 12.4 A list of recent folders that is nested too deeply counts as damaged, and a name that is too long for the system gets 404. Verify in `tests/test_access_guard.py`
- [x] 12.5 A photo that can't be opened for its details is logged without a traceback. Verify in `tests/test_images.py`
- [x] 12.6 God Mode says when it can't ask for what it needs. By hand in the demo: an answer 500, a failed request and a closed app, each with People Coverage or a suggestion switched on: before, nothing was said; now the message appears, and God Mode can be started again. Then the checks of 8.3 and 10.1 once more
- [x] 12.7 Run all tests once more, with this change archived, and the linter: 1734 passed, 8 skipped, 24 expected to fail

## Workflow follow-up

- Archive the change after the review, which updates `openspec/specs/` and creates the spec `local-access`.
- Ask the owner the open question of `design.md` about an `Origin` without a port.
