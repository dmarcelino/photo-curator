# Tasks

## 1. Safety net and package

- [ ] 1.1 **Not verified on Windows with the unchanged code.** There it passes with the new code, against the values recorded from the old one. Add a test that records today's tiers, groups and TOP N with scores for a generated folder with sharp, soft, blurry, similar, HEIC and RAW photos. Verify that it passes on the unchanged code on macOS, Windows and Linux
- [x] 1.2 Record in `design.md` how long Cull, Dedup and Rank take today for 250 generated 12-megapixel photos, a third of them blurry or similar, together with the command that was used
- [x] 1.3 Move `raw_loader.py`, `photo_dedup_batch.py`, `photo_ranking_v3.py` and `photo_export.py` into `curator/` without other changes, and adapt imports. Verify that the full test suite passes and Git shows the files as renamed
- [x] 1.4 Move the sharpness functions, listing, file types, pairs and folder checks from `photo_curator.py` into `curator/`. Verify that the full test suite passes, and with a new test that importing any module of the package doesn't load Flask or `photo_curator`
- [x] 1.5 Include the package in `packaging/build.py`, and update `CHECKSUMS.txt` for the moved files. Verify that the source and Mac bundles build and pass `packaging/smoke_test.py`

## 2. Saved data

- [x] 2.1 Add the data folder with `PHOTOCURATOR_DATA`, and point the tests and the smoke test to a folder of their own. Verify with tests for the path on each system, the permissions, and that a full test run creates nothing in the real data folder
- [x] 2.2 Add the database with its tables, format version and upgrades. Verify with tests for a new file, an upgrade that keeps marks, a newer format that is refused and stays unchanged, and a folder without write permission
- [x] 2.3 Set damaged data aside and start anew. Verify with tests for a file that is no database and a cut-off database that the old file is kept, and that a full disk doesn't cause this
- [x] 2.4 Add photo identities and matching of renamed photos. Verify with tests for a renamed, a replaced, a copied and a touched photo, a moved folder, and two RAW files that differ only in their preview
- [x] 2.5 Refuse a photo folder that contains the data folder, before anything is created. Verify with tests for the usual place and for `PHOTOCURATOR_DATA` inside the photo folder
- [x] 2.6 Describe the data folder, its content and how to delete it in `README.md` and `SECURITY.md`. Verify that no text still says that signatures or marks are in the temporary folder

## 3. Measuring

- [x] 3.1 Add measuring with reuse for `cull`, `dedup`, `orb` and `rank`, saved per photo. Verify with tests that a second run decodes nothing, that raising one version repeats only that step, and that an unreadable photo is tried again
- [x] 3.2 Save nothing for a photo that changes while it is measured, and report it. Verify with a test that replaces a photo during measuring
- [x] 3.3 Add a test with fixed expected values for each step, whose message says to raise the version. Verify that it fails when a formula is changed on purpose, and that it passes on macOS, Windows and Linux
- [x] 3.4 Verify with a test that two processes that measure the same folder at the same time both finish, with the same values as one process alone

## 4. Deciding

- [x] 4.1 Add the settings dataclass and calculate tiers from saved values. Verify with tests that another strictness decodes nothing and that manual marks win over measured tiers
- [x] 4.2 Add grouping in two passes. Verify with tests for a blurry photo similar to a sharp one, a blurry photo between two sharp ones, and that the groups of selectable photos equal those from 1.1
- [x] 4.3 Add the selection with a reason for every photo. Verify with a test for each reason, and that every photo of the folder has exactly one

## 5. The page

- [x] 5.1 Let Cull use the pipeline, and move manual marks to the database. Verify that the tests from 1.1 and all mark tests pass, and with new tests for a renamed photo and a copy
- [x] 5.2 Let Dedup use the pipeline and remove the signature file. Verify that the tests from 1.1 and the chaining tests in `tests/test_pipeline.py` pass
- [x] 5.3 Let Rank use the pipeline and score every photo, those that can be selected first. Verify with tests that blurry and similar photos get scores but don't appear in the TOP N, and that stopping during the second part leaves the TOP N complete
- [x] 5.4 Show problems with the saved data on the page. Verify with tests for damaged data, a newer format and a folder without write permission, and in the browser for one of them
- [x] 5.5 Run God Mode, a manual mark, a restart and God Mode again in the browser. Verify that the second run is fast, the mark is kept, and the page looks and works as before
- [x] 5.6 Remove code that nothing uses any more, such as the JSON signature cache and the unused group adapters in the Dedup module. Verify that the full test suite passes

## 6. Command line

- [x] 6.1 Add `run` with its options and a readable list. Verify with tests that its result equals God Mode's for the same folder, that its defaults equal those in the page's HTML, and that wrong options are refused before anything is measured
- [x] 6.2 Add the export to `run`. Verify with tests for a normal export, the default profile and an output folder inside the photo folder
- [x] 6.3 Add `--json`, the exit codes and escaping of control characters. Verify with tests for each exit code, and that the standard output is valid JSON also with warnings and unusual file names
- [x] 6.4 Handle Ctrl-C. Verify with tests that interrupt a real process during measuring and during the export, and that the next run continues
- [x] 6.5 Save a record for every run. Verify with tests for a finished, a failed and an interrupted run
- [x] 6.6 Add `doctor`. Verify with tests for a working setup, missing RAW support and a data folder that can't be used
- [x] 6.7 Describe both commands in `README.md` with examples, and verify that each example runs as written

## 7. Integration checks

- [x] 7.1 Extend `packaging/smoke_test.py` with a run of the command line on the same photos, using the bundle's own Python. Verify that it passes for the Mac bundle on Python 3.9, and that it selects the same photos as the page
- [x] 7.2 Extend `tests/test_originals.py` with the command line, for a finished, an interrupted and a failed run. Verify that the photo folder is unchanged in each
- [x] 7.3 Repeat the measurement from 1.2 for a first and a second run, and record both in `design.md`. Verify that the time until the TOP N is final is at most 10% longer than before, or explain the difference there
- [ ] 7.4 **Partly verified.** The test suite passes on Windows and Linux in GitHub Actions, and on macOS only locally, because no GitHub macOS runner was available. The Mac bundle passes its smoke test locally; the Windows and Linux bundles were not built. Verify that the full test suite and the bundle smoke tests pass on macOS, Windows and Linux in GitHub Actions
