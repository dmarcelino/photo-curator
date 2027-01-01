# Tasks

Work with `PHOTOCURATOR_DATA` set to a scratch folder: this change has a new data format.

## 1. Saved decisions

- [x] 1.1 Add format 5 with the table `decision` to `curator/store.py`, with `decisions()`, `set_decision()` and `restore()`. Verify with new tests in `tests/test_store.py`: data of format 4 is taken over unchanged, a later decision replaces an earlier one, a renamed photo keeps its decision, a replaced one loses it, and `restore()` only takes back removals of its folder.
- [x] 1.2 Say in `SECURITY.md` and `README.md` that included and removed photos are stored per folder, and how to undo them. Verify by reading both against design decision 1.

## 2. The rules, and `run`

- [x] 2.1 Add `kept()` and `chosen()` to `curator/decide.py`, and let `left_out()` and `select()` take the decisions (reason `removed`, detail for an included photo). Verify with new tests in `tests/test_decide.py` for the scenarios of "Standard selection" and "Reasons".
- [x] 2.2 Add `standing()` to the deduplicator in `curator/dedup.py`, and let `Analysis.best()` and the groups in `curator/pipeline.py` follow it. Verify with new tests in `tests/test_dedup.py`: one included frame replaces the pick, two both stand, a photo that was grouped as left out never stands, and the groups are the same with and without an inclusion.
- [x] 2.3 Let `coverage.choose()` take the included photos, which no step takes out. Verify with new tests in `tests/test_coverage.py` for the three new scenarios of `people-coverage`, and that every existing test there still passes.
- [x] 2.4 Let `run()` read the decisions once and apply them, and `curator/cli.py` say them: `decided` for each photo, and the counts in the message. Verify with new tests in `tests/test_cli.py`: included blurry photo selected, removed photo with the reason `removed`, included photo of another type counted as not selected, and no word about decisions without any.

## 3. The page's Python

- [x] 3.1 Move the building of Dedup's cards out of `run_dedup()` into a function of `web/session.py`, which a decision has to call too, without changing what it returns. Verify that `tests/test_dedup.py`, `tests/test_step_inputs.py` and `tests/test_start_and_end.py` pass unchanged.
- [x] 3.2 Hold the decisions per folder in the session, and let Cull, Dedup and Rank take their photos with them. Rank records the included photos that it could not take, and which names depend on an inclusion. Verify with new tests in a new file `tests/test_decisions_page.py`: an included blurry photo is handed on by Cull and ranked, an included frame replaces Dedup's pick, and an included photo of another type is named with its reason.
- [x] 3.3 Add `POST /api/decision`, take out `/api/exclude` and `/api/restore`, make the selection with `decide.chosen()`, keep the removals when Rank starts, and add `decisions`, `included_changed`, `included_out` and `only_included` to the answers. Verify in `tests/test_decisions_page.py`: each scenario of `photo-decisions` and of "Removing photos in both steps", a request for a photo that no step holds is refused and saves nothing, and the tests that used the old routes pass with the new one.
- [x] 3.4 Verify that the page and `run` select the same photos with decisions, with a test in `tests/test_decisions_page.py` that compares both for one folder with an included blurry photo, an included frame of a burst and a removed photo, with and without People Coverage.

## 4. The page's script

- [x] 4.1 Add the button "Include" to the large view, with the key `i`, and the mark on the cards of Cull, Dedup, Rank and Finish. Verified by: `tests/test_architecture.py` (ids and addresses), a new part of `tests/browser_smoke.py` that includes a photo in Rank and sees the mark and the button's state after a reload, and by hand in the demo for Cull, Dedup and People.
- [x] 4.2 Use the new route for Remove and "restore all", and show the notes of the ranking: included photos changed, included photos that are not selected, and a selection larger than TOP N. Verified by: `tests/browser_smoke.py` (remove and restore in its existing run), and by hand in the demo for the three notes.

## 5. Faces in the order of the ranking

- [x] 5.1 Add `best_first()` to `curator/people.py` and use it in `/api/people` when the folder of People is ranked. Verify with new tests in `tests/test_people.py` (order, ties and photos without a score) and `tests/test_people_page.py` (ranked folder, other weights, folder that is not ranked). The page needs no change: nothing in the script depends on the order.

## 6. Original file names

- [x] 6.1 Move the choice of an exported file's name out of `_export_one()` into `names_for()` in `curator/export.py`, with the same names as before. Verify that `tests/test_export.py` passes unchanged.
- [x] 6.2 Add original file names to `names_for()` and `export_photos()`, with the note for a photo that got a number, and the field `original_names` of `Settings`. Verify with new tests in `tests/test_export.py` for the scenarios of "Original file names" and "Two photos with the same exported name".
- [x] 6.3 Add `--original-names` to `run`, and `original_names` to the request of `/api/export`, which refuses a value that is not true or false. Verify with new tests in `tests/test_cli.py` and `tests/test_export.py`, and `tests/test_invalid_requests.py` for the refusal.
- [x] 6.4 Add the checkbox to the export panel, remembered in the browser like the profile. Verified by: `tests/test_architecture.py` (ids), a new part of `tests/browser_smoke.py` that exports with the checkbox on and looks at the names, and by hand in the demo that it is still on after a reload.

## 7. Documents and the whole

- [x] 7.1 Update `ARCHITECTURE.md`: the index of decisions (removals are saved, [add-finish-step] decision 13 replaced in part; export names, [read-only-originals]; the size of the selection, [people-coverage]), the terms "Removed", "Included" and "Left out", the locks, and the levels if they changed. Verify with `tests/test_architecture.py`.
- [x] 7.2 Update `README.md` for users: Include, that removals stay, the order of faces, and original file names. Verify by reading it against the specs of this change.
- [x] 7.3 Run all tests, the linter and `tests/browser_smoke.py` once, on the final state, and `openspec validate --strict`. Verify that all pass, and report what was checked by hand in the demo.

## 8. The order by date, and the large view

- [x] 8.1 Let Rank and People read and hold when their photos were taken, and give each card of the ranking its date. Add `oldest_first()` to `curator/people.py`, and the `order` of `/api/people`, which answers with the order that it used and whether the folder is ranked. Verify with new tests in `tests/test_people.py`, `tests/test_people_page.py` and `tests/test_decisions_page.py`, and with `tests/test_answers.py`.
- [x] 8.2 Add the two pills "By rank" and "By date" above the photos of Finish and of People, of which one is selected. Verify with a new part of `tests/browser_smoke.py` for both, and that Rank and an export stay as they are.
- [x] 8.3 Take "Restore all" out of the large view. Verify with `tests/test_architecture.py` (ids) and in the browser test that the large view of Rank has no such button while photos are removed.
- [x] 8.5 Remember both orders in the browser. Verify in the same part of `tests/browser_smoke.py`, after a reload.
- [x] 8.4 Update `README.md` and `ARCHITECTURE.md`, and run all tests, the linter, `tests/browser_smoke.py` and `openspec validate --strict` once on the final state.

## Workflow follow-up

- Commit in the order of the groups, with moving (3.1, 6.1) apart from changing, when the owner asks for commits.
- Archive the change after review, which syncs the specs.
