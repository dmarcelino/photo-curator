# Tasks

Each group is one commit, and the group says which kind: deleting or moving code, changing behaviour, or adding something. None mixes them. A test for new behaviour is written first and seen to fail.

For each commit, run the test files it touches, with the command of `AGENTS.md`. The linter and the page checks of `tests/test_architecture.py` are quick and can run as often as needed. **The whole suite runs once, in 9.1, on the last commit.** The specs are updated when the change is archived.

A change of the script is verified in three ways, and each task says which apply:
- **The page checks** of `tests/test_architecture.py`: `test_the_script_parses`, `test_every_address_in_the_script_is_a_route` and `test_every_id_in_the_script_exists`. If an address in the script is built with a new variable, `Page.values()` there has to know what it can be. No comment in the script may contain an address with slashes.
- **The browser test**, `tests/browser_smoke.py`, with the command of `AGENTS.md`. It keeps its five scenarios: what is new goes into those that exist.
- **By hand in the demo** (`.venv/bin/python tests/demo.py`, which prints its address), in a browser. It uses generated photos and its own data folder. The pull request lists what was checked by hand.

## 1. Delete what nothing uses (deleting; no behaviour changes)

- [x] 1.1 Repeat the search of the design, decision 10, for `toggleStatus`, `cullCard`, `status-toggle`, `renderedCount` and `photoIdx` in `web/`, `tests/`, `packaging/`, `docs/` and the files in the root. Verify that it finds only the places that the design names; if it finds another, stop and say so in the pull request
- [x] 1.2 In `web/static/page.js`, delete `toggleStatus()`, `renderedCount` and `photoIdx` with every line that writes them, and `.status-toggle` in the selector of the gallery's click handler. Reduce `cullCard()` to what it does for Dedup and rename it `dedupCard`. In `web/static/page.css`, delete the two rules of `.status-toggle`. Verify with the page checks, and that the markup of a Dedup card is the same as before, by comparing `outerHTML` of one card in the demo before and after
- [x] 1.3 Verify in the browser test that the first scenario still passes (it runs Dedup in God Mode), and by hand in the demo: after Dedup, a card says "Best of N" or "KEPT", a click opens the large view, and in Cull a click on a badge still changes the tier
- [x] 1.4 Commit. Verify that the commit touches only `web/static/page.js` and `web/static/page.css`

## 2. One function changes a tier (moving; no behaviour changes but a message)

- [x] 2.1 In `web/static/page.js`, let the button of the large view (`lbToggle`) call the function that the gallery uses (`cullSetTier`), which returns a promise for that, and keep in the handler only what the large view does afterwards (design, decision 11). Verify with the page checks
- [x] 2.2 Verify by hand in the demo, because the browser test doesn't set a tier: in Cull, change a tier in the grid and in the large view; the badge, the three numbers and the text of the button follow each time, and Dedup then says that it uses the changed photos. Verify that `tests/test_marks.py` passes unchanged
- [x] 2.3 Commit

## 3. The app says what it holds (adding)

- [x] 3.1 Write the tests first, in a new file `tests/test_state_answer.py`, with the fixtures `app`, `client` and `threads` and generated photos: (a) after `reset_state()`, the answer to `GET /api/state` is exactly the table of the design, decision 1, with four nulls and the defaults (`topn` 50, the three switches false, `alike` as `faces.CURRENT.alike`, the five weights as `DEFAULT_WEIGHTS`); (b) while a Cull is held with `threads.hold()`, `running` is `cull` and `running_folder` its folder, and both are null when it has ended; (c) a start of Rank for another folder that is refused with 409 leaves the answer as it was; (d) after Rank with `topn` 20, `people_coverage` off and one weight changed, `ranked_folder` and `folder` are the folder and `options` has these values, and after `/api/weights` with other values it has those; (e) with `native_folder_dialog` replaced, Browse to another folder changes `folder` and leaves `ranked_folder`; (f) asking changes nothing: a deep copy of `app.state` made before is equal after three requests, also with a photo in `excluded` and one in `taken_out`, and `GET /api/progress/rank` still leaves both out and counts them; (g) the keys of `options` are those that `/api/weights` accepts, so that an option that the app learns to hold can't be forgotten here; (h) `POST /api/state` gets 405. Verify that all fail with 404 before 3.2
- [x] 3.2 Add the function that gives the options next to `_take_options()`, and the route `api_state` (design, decision 1): it reads `state` and calls `ranked_folder()`, takes no lock, and reads `running` before `started_for`. Verify that `tests/test_state_answer.py` passes, and `tests/test_architecture.py` (only `claim` and `_ending` write `running`; one function starts steps)
- [x] 3.3 Add `/api/state` to `RECORDED` in `tests/test_answers.py`, with a line for each field of the table, and ask for it in `test_the_fields_of_every_answer` at least before a folder is chosen, after Rank, and while a step runs, so that each of the four fields that can be null is seen as null and as text. Verify that the test fails when a field is removed from the route, and passes with all of them
- [x] 3.4 In `tests/test_access_guard.py`, add a test that `GET /api/state` gets 403 with another site in `Host` and with another site in `Origin`, and 200 from the app's own address. Verify that it passes, and `test_the_guard_checks_every_request` in `tests/test_architecture.py` unchanged
- [x] 3.5 Commit. Verify that the commit touches only `photo_curator.py` and tests, and that nothing in `curator/` changed

## 4. Two functions for asking (changing behaviour: a time limit, and a message where there was none)

- [x] 4.1 Add `ask()` to `web/static/page.js` (design, decision 6) and use it, with the limit, for `/api/weights`, `/api/exclude` and `/api/restore` (three places), `/api/toggle-status`, `/api/crop`, `/api/brighter`, `/api/people/ignore`, the start of an export, and the four addresses that God Mode asks before its first step. Use it without a limit for `/api/run/…`, `/api/browse` and `/api/browse-output`. Keep every message that exists word for word. Leave the requests that the design lists as "left as they are". Verify with the page checks
- [x] 4.2 Add `keepAsking()` (design, decision 7) and let `poll`, `pollExport` and `followInstall` use it. `poll` keeps what it does with an answer and calls `loseStep` as today. The export and the download get their `lost`. Let the start of an export follow the running one after a refusal with 409. Verify with the page checks
- [x] 4.3 Extend the fifth scenario of the browser test (`test_a_lost_connection_while_a_step_runs`), before it cuts all answers off: cut one answer to `/api/progress/cull` off, let the next ones through, and check that no message appears, that the button still says Stop and that the progress still says "Culling". Then the existing part, with its count of failed requests raised by that one. Verify that the scenario passes, and that it fails when `keepAsking` gives up after the first failure
- [x] 4.4 Verify that the other four scenarios pass unchanged: a start without an answer still says "Cull couldn't be started. Is Photo Curator still running?", God Mode still stops after a failure with its message, and the export of the first scenario still ends with "Saved in"
- [x] 4.5 Verify by hand in the demo, with the browser's developer tools blocking one address at a time (nothing protects these): (a) `/api/progress/export` blocked, then Export: after about 3 seconds the page says that the connection was lost, shows the export button and no "Saved in"; unblocked, a press on Export follows the running export or starts a new one; (b) `/api/exclude` blocked: removing a photo says that this couldn't be saved, and the photos stay; (c) `/api/people/problem` blocked, People Coverage on, God Mode: it says that it couldn't be started, and both buttons work; (d) Browse left open for more than 10 seconds and then used: the folder is chosen. The download for People can't be tried in the demo, which has the model: say so in the pull request, and that `followInstall` was read against the design
- [x] 4.6 Commit

## 5. The page takes what the app holds (changing behaviour)

- [x] 5.1 Change the end of the first scenario of the browser test first (`test_from_the_settings_to_the_export`), so that it fails before 5.2 to 5.4. Before the reload, remove one photo in Finish and note the names of the cards. After the reload, expect: the step is Rank, the folder field has the photo folder, the cards are the same names without the removed one, `#removedN` says 1, and `#topn` has its value. Then open Finish and expect the crop switch on and the badge "Cropped" on the same photo. Keep the last check that both buttons are ready. Verify that it fails now because the page opens Cull
- [x] 5.2 Add the function that takes an answer of `/api/state` (design, decision 2) and the loading code (decision 3): Start and God Mode disabled until the answer is there or failed, the folder into `folder`, the folder field and `loadDates()`, then join, or open Rank, or stay in Cull. Keep the request for a running export at the end, which 4.2 changed. Verify with the page checks, and that the scenario of 5.1 passes
- [x] 5.3 Change `joinStep` (design, decision 4): after a refusal it asks `/api/state` first and doesn't follow without an answer; it takes the ranked folder from the answer; `runCoverage` stays false. Change the end of a followed step in `poll` (decision 5). Delete `optionsSent` with the three places that set it, the condition at the end of Finish in `poll`, and the condition on `topn` in the export request. Verify with the page checks, and that a search for `optionsSent` in the repository finds nothing outside `openspec/changes/archive/`
- [x] 5.4 Extend the second scenario of the browser test (`test_a_second_start_leads_to_the_step_that_runs`): while Cull is held, reload the first window and expect Cull open, the progress "Culling" and the Stop button, without a press on Start. Name the requests that the reload cuts off in `expected`, as the first scenario does. The rest of the scenario stays: the second window is refused, follows, and stops the Cull, and both windows then say "Stopped". Verify that it passes, and that it fails when the loading code doesn't join
- [x] 5.5 Update what the test files say about themselves: the first lines of `tests/browser_smoke.py`, if they list what the scenarios cover, and the sentence in `AGENTS.md` under "Done means" about what the browser test covers, which gets the reload during a step, the reload after Rank and the dropped answer, within the same line. Verify that `tests/test_architecture.py` passes (the paths in `AGENTS.md`)
- [x] 5.6 Verify by hand in the demo what the browser test doesn't cover: (a) set TOP N to 20 and switch People Coverage on before anything is ranked, reload: Rank shows both, and the page is in Cull with the folder and its dates; (b) rank, remove two photos in Rank, reload: the same photos without the two, "Removed 2", and "restore all" brings them back; (c) a second window opened after Rank shows the same; (d) start a search in Finish with a TOP 20 in one window and press Start in Finish in a second window that says 50: its control says 20, and after the search an export from there has 20 files; (e) with `/api/state` blocked in the developer tools, reload: a message, Cull with the defaults, and Start works; (f) set strictness to 1.3, reload: Cull shows 1.00, as the requirement about the settings says; (g) reload during God Mode in Cull: the page follows Cull to its end, and starts no Dedup
- [x] 5.7 Commit

## 6. A Stop before the start is answered (changing behaviour)

- [x] 6.1 Extend the fourth scenario of the browser test first (`test_a_start_that_gets_no_answer`), after its existing part: hold the answer to `/api/run/cull` back for a moment in the route, press Start and then Stop, and expect the button to say "Stopping…", exactly one request to `/api/stop/cull`, sent after the answer to the start, and the progress "Stopped". Verify that it fails before 6.2, because the Stop is sent before the answer
- [x] 6.2 Change `startStep` and `doStop` (design, decision 9): a Stop while the start is on its way is remembered, sent when the start is accepted, and dropped when it is refused, also with 409. Verify with the page checks and that the scenario of 6.1 passes
- [x] 6.3 Verify that `tests/test_start_and_end.py` passes unchanged (the app keeps a Stop from the claim on), and by hand in the demo: God Mode stopped right after its start ends in Cull with "Stopped" and starts no Dedup. The case of a second window that presses Start and Stop in the same step is not covered by a test: check it by reading `refuseStep` and say so in the pull request
- [x] 6.4 Commit

## 7. `autocomplete="off"` (changing behaviour of the browser only)

- [x] 7.1 Add the attribute to the controls that the design, decision 12, lists: in `settingsHTML()`, `renderWeights()` and `renderDates()` of `web/static/page.js`, and on `folderInput` in `web/templates/page.html`. Verify with the page checks, and with a search that every `<input` and `<select` that these three functions make has it
- [x] 7.2 Verify by hand in the demo, in Chromium and in one other browser if there is one: set TOP N to 20, open another address in the same tab and go back; Rank shows 20, which is what the app holds, and the folder field has the chosen folder. Nothing else protects this
- [x] 7.3 Commit

## 8. Documents (adding)

- [x] 8.1 In `ARCHITECTURE.md`, add the line for this change to "Steps of the page" in the index of decisions, naming what it replaces in one-way-to-start (decision 7), and the paragraph about `/api/state` and the two functions to "The files of the page" (design, "Earlier decisions that this replaces"). Verify that `tests/test_architecture.py` passes
- [x] 8.2 In `README.md`, add the sentences about a reload under "Run" (design, "Documents"). Verify by reading that they claim no more than is true: the settings of Cull and Dedup and the selected dates start anew, and nothing outlasts the app
- [x] 8.3 Commit

## 9. The whole

- [x] 9.1 On the last commit, run all tests once, the linter, and `tests/browser_smoke.py`, with the commands of `AGENTS.md`. Verify that everything passes, that `tests/test_recorded_results.py` and `tests/test_cli.py` passed without a change to them, and that the number of tests that are expected to fail is the same as before this change
- [x] 9.2 Check the change against its specs: each scenario in `specs/step-control/spec.md` and `specs/finish-step/spec.md` is covered by a test that is named in these tasks or by a check by hand that the pull request lists. Verify with `openspec validate page-follows-the-app --strict`

## 10. What a review found (changing behaviour, each with a test or a check that failed before)

- [x] 10.1 Cull or Dedup replaces the ranking for `/api/state` (design, decision 13). Verified with `tests/test_state_answer.py`
- [x] 10.2 The page sends no options before it has those of the app, and keeps what the user changed on top of them (decisions 2 to 5). Verified in the first scenario of the browser test, which holds the first answer back and cuts it off, and by hand with every answer cut off: a change, Start and God Mode send nothing. This replaces what 5.6 (e) expected, that Start works then. Also by hand, with the answer cut off after a refusal and at the end of a followed search, and for how alike faces must be
- [x] 10.3 A followed Rank ends with the photos that its controls say (decision 5). Verified by hand, with the answer held back while TOP N is changed in either window
- [x] 10.4 A Stop after the answer to an accepted start was lost (decision 9). Verified in the fourth scenario of the browser test, and by hand that another folder's step goes on
- [x] 10.5 Two windows with other options in the second scenario of the browser test, and a test that the folder of a step is not the chosen one. Verified that each fails when the code is broken on purpose

## Workflow follow-up

- Archive the change, so that `step-control` and `finish-step` are updated. Let the link of this change at the end of `ARCHITECTURE.md` point to the archived design.
