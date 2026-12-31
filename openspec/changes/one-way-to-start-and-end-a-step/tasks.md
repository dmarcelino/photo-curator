# Tasks

Moving code, changing behaviour and adding something are separate commits, in this order. At each commit, the test files that it touches, `tests/test_architecture.py`, `tests/test_answers.py` and the linter pass. The whole suite runs once, at the end (7.2). Tests and the demo use generated photos only.

No test runs the page's script. A change of the page is therefore verified in two ways, named in its task: the checks of `tests/test_architecture.py` (the script parses, its addresses are routes, its ids exist), and by hand in the demo (`.venv/bin/python tests/demo.py`). The pull request lists what was tried by hand.

## 1. Record the answers that no test records yet (tests only, the first commit)

- [x] 1.1 In `tests/test_answers.py`, record the fields of `/api/toggle-status`, `/api/browse`, `/api/browse-output` (both with a replaced folder dialog), `/api/people/problem`, `/api/crops/problems`, `/api/brighter/problems` and `/api/people/delete`. Verify that the test passes on the unchanged app, and fails with the field's name when one is renamed in a scratch copy
- [x] 1.2 In the same file, record that `/api/exclude`, `/api/restore` and the POSTs to `/api/crop` and `/api/brighter` answer with the same fields as `/api/weights`, and that a refusal is `error` with a text. Verify as in 1.1
- [x] 1.3 Commit these tests alone, before any change of the app. Verify that the commit touches only files under `tests/`, and that these tests and the linter pass

## 2. Move: one list of steps, one definition of each entry, one ending (no change of behaviour)

- [x] 2.1 Define the list of the five steps once in `photo_curator.py`, and use it in `api_stop`, `api_progress` and `api_delete_people`. Let `STEPS` in `tests/step_helpers.py` read it. Verify that `tests/test_start_and_end.py` still has its 20 cases with the same results (14 expected failures), and that `tests/test_answers.py` passes
- [x] 2.2 Move each step's entry out of `_initial_state()` into a function of its own that returns the complete entry: also `cancel`, `src_folder`, `complete` and `outdated` where the step has them (design, decision 2). `_initial_state()` calls them, `reset_state()` stays, and `api_delete_people` uses People's. The `run_…` functions still set their fields as before. Verify that the tests of the steps pass without a changed test
- [x] 2.3 Move the common ending of the five `run_…` functions (`Stopped`, an error with its log and status, `running = False`) into one context manager, and use it in all five. It sets nothing new yet. Verify that `test_a_step_that_fails` passes for all five steps and that the tests of the steps pass without a changed test
- [x] 2.4 Add the helper in `tests/step_helpers.py` that runs a step in the test's thread (design, decision 8), with today's behaviour, and use it in the five fixtures and in the tests that call a `run_…` function directly (`tests/test_several_at_once.py`, `tests/test_originals.py`, `tests/test_people_coverage_page.py`, `tests/test_finish_step.py`; `tests/test_start_of_rank.py` starts `run_rank` in a thread of its own and is looked at in 3.2). Verify that these tests pass, and that `tests/benchmark.py` still runs, also after 3.1
- [x] 2.5 Commit the move. Verify that no answer changed: `tests/test_answers.py` and `tests/test_recorded_results.py` pass unchanged

## 3. Change: one function starts every step, and a second start is refused

- [x] 3.1 Write the function that starts a step, in the order of design decision 3 (refuse or claim under `_run_lock`; load models; empty the entry but keep `running` and `cancel`; start the thread), and let `api_run` use it for all five steps. `_start_finish` and the special case for Rank go. Remove every `cancel = False` and every emptying of the entry from the `run_…` functions; Rank's entry is still emptied under `_ranking_lock` together with `excluded` and `taken_out`. Update the helper of 2.4 to claim and empty as the app does. Verify with the next tasks
- [x] 3.2 Remove the marker `LOSES_STOP` from `test_stop_right_after_start` in `tests/test_start_and_end.py`, so that all five steps must keep the Stop. `test_a_search_for_an_earlier_ranking` in `tests/test_finish_step.py` ranks another folder during a search, which is refused now: let it do that after the search. Verify that the five cases pass, and that the tests of `tests/test_start_of_rank.py` pass, adapted where they started `run_rank` without the claim: a Stop while Rank waits for a request, while it loads the model, and a Rank after a stopped one
- [x] 3.3 Answer a start with 409, `error`, `running` and `folder` while a step runs (design, decision 5), as the first thing under the lock. Remove the branch of `finish_problem` that can't be reached any more. Remove the `xfail` marker of `test_a_second_start_is_refused`. Verify that its five cases pass: every second start is refused, the answer names the running step, and the session and the recent folders are unchanged
- [x] 3.4 Change the two tests of `tests/test_finish_step.py` that expect 400 and "still running" for a search started while Rank or a search runs (`test_while_the_search_is_running`, `test_while_rank_is_running`) to expect 409. Verify that they pass and still find "still running" in the reason
- [x] 3.5 Record the 409 answer in `tests/test_answers.py`: `error` (text), `running` (text) and `folder` (text). Verify that the test fails with the field's name when one is renamed in a scratch copy
- [x] 3.6 Add tests that a start which is refused for another reason leaves no claim and no emptied results: Rank with People Coverage and People with a model that can't be loaded, and an unexpected error while a model loads. Also that a start which is refused while a step loads its model names the new folder. Verify that the answer is as before (400 for the model), that the last ranking and the people found are still there, and that the next start is accepted
- [x] 3.7 Add tests that an export, the installation and reading dates start while a step is held, and that a step starts while an export is held (fixture `threads`). Verify that none is refused

## 4. Change: every step says how it ended

- [x] 4.1 Add `outcome` to the five entries, let the context manager of 2.3 set it (`finished`, `stopped`, `failed`) before `running` becomes false, let the start set it to `None`, and return it from `/api/progress/<step>` for the five steps. `complete` stays where each step sets it. Remove the `xfail` marker of `test_a_field_says_that_a_step_failed`. Verify that its five cases pass
- [x] 4.2 Add tests to `tests/test_start_and_end.py`, over the list of steps: `outcome` is `finished` after a step that ran to its end, `stopped` after a step that was stopped, and `null` while a step is held. Verify that they pass for all five steps
- [x] 4.3 Add tests that `outcome` and `complete` stay different: a Cull with a range of dates without a photo ends as `finished` and a Dedup after it uses the folder; a Rank that is stopped while it scores the photos that are left out ends as `stopped` with the TOP N of a complete run. Verify that they pass, and that the existing tests about a stopped Cull (`tests/test_date_range_page.py` and those of `_culled_names`) pass unchanged
- [x] 4.4 Record `outcome` (`null or text`) in the progress of the five steps in `tests/test_answers.py`. Verify that `dates`, `export` and `install` have no such field and that the test passes
- [x] 4.5 Let the tests and fixtures that mean "did it succeed" read `outcome` instead of the start of the status: the fixtures of `tests/conftest.py`, `wait_until_done` and its users where they only check for success, and `wait_for` in `packaging/smoke_test.py` for the five steps (it keeps the text for the installation and the export). Tests that check a text keep it. Verify that `grep -n "startswith('Error')" tests/conftest.py` finds nothing, and that the changed test files pass

## 5. Change: the page follows the running step, and God Mode stops after a failure

- [x] 5.1 In `startStep` and `refuseStep`: on an answer with status 409, do what a refusal does for the step that was not started, then open the running step, set `runningStep` and `runFolder` from the answer, show the progress and the Stop button, and call `poll` for it (design, decision 7). Verified by the page checks of `tests/test_architecture.py`, and by hand in the demo: start Cull, reload the page, choose the folder, press Start, see the message and the progress of the running Cull, press Stop and see it stop; and with a second window, press Start in Cull while Rank runs and see that window open Rank. Nothing else protects this
- [x] 5.2 In `poll` and `godRun`: pass the step's `outcome` on, go on only after `finished`, and after `failed` say which step failed and why, without the message that God Mode is complete. Verified by the page checks of `tests/test_architecture.py`, and by hand in the demo: God Mode with every step finishing ends in Finish as before; God Mode stopped with its button stays in the step as before; God Mode with a step made to fail (say in the pull request how, for example an error raised for its first photo by a start script of the demo) stops in that step, names it and the reason, and starts no further step; God Mode with a range of dates without a photo ends in Rank as before (the page itself refuses such a range, so this needs its check switched off in the browser). Nothing else protects this
- [x] 5.3 Try by hand in the demo that nothing else on the page changed: each step started and stopped by hand, a start refused for a missing model (the last ranking is still shown), another folder chosen while a step runs, and an export during People. Verify that the browser's console has no error except its own line about each refused request, and list in the pull request what was tried

## 6. Add: the rule and the documents

- [x] 6.1 Add the rule to `tests/test_architecture.py` that `threading.Thread(` appears in the page's Python only in the function that starts a step and in `api_dates`, `api_install_people` and `api_export`. Verify that it passes, and that a thread started in a route fails it in a scratch copy, with a message that says where threads may start
- [x] 6.2 Add the part "Starting and ending a step" to `ARCHITECTURE.md` (design, "Earlier decisions that this replaces"): the list of steps, the order of a start, what the ending guarantees, `outcome` next to `complete`, and what `_run_lock` and `_ranking_lock` protect. Add the line for this change to its index of decisions, naming what it replaces in add-finish-step, parallel-analysis and people-coverage, and extend its opening sentence and the line about it in `AGENTS.md`. Verify that `test_architecture_md_has_the_same_levels` and `test_every_path_in_agents_md_exists` pass
- [x] 6.3 Remove from `AGENTS.md` the trap about separate code for starting and ending each step, which is no longer true. What is left of it stays: each step checks `cancel` and sets `complete` itself. Verify that the file has no more lines than before
- [x] 6.4 Say in the part about God Mode of `README.md` that it stops at a step that failed and says why. Verify the sentence against 5.2

## 7. Integration checks

- [x] 7.1 Verify the three aims in the code: `grep -n "\['running'\] = \|'running': True\|running=True" photo_curator.py` shows writes for the five steps only in the code that starts and ends a step (export, installing and dates keep theirs); no `run_…` function writes `cancel`; no field of a step's entry is first written outside its entry function (no `.get(` is needed for one)
- [x] 7.2 Run the whole suite and the linter. Verify that `tests/test_start_and_end.py` has no `xfail` left for a second start, a Stop right after Start or the field for a failure, and that the tests that compare the page with the command line (`tests/test_cli.py`, `tests/test_recorded_results.py`) pass unchanged
- [x] 7.3 Run `openspec validate one-way-to-start-and-end-a-step --strict`. Verify that it passes

## 8. Corrections after a review

- [x] 8.1 When a followed step ends: put the page back if another folder is chosen, for every step; send no options of this page; don't take over People Coverage from its own switch. After a refused Cull or People, show the results that are still there. Verified by the page checks of `tests/test_architecture.py`, and in the demo with two windows in a browser that a script controls. Nothing else protects this
- [x] 8.2 Add a test that a step also ends as `failed` after something that isn't an `Exception`, and the rule about who writes `running` and `cancel`. Verify that each fails when the code is changed accordingly
- [x] 8.3 Correct in `README.md` when People can run

## Workflow follow-up

- [ ] Archive the change, so that `step-control` becomes a spec and "God Mode ends in Finish" in `finish-step` is updated. Let the link `[one-way-to-start]` at the end of `ARCHITECTURE.md` point to the archived design
