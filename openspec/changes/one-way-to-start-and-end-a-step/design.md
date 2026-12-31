# Design

## Context

See `proposal.md` for the reasons. What matters for the approach, in `photo_curator.py` as it is:

- **Starting.** `api_run` has a branch per step and `_start_finish` is a fifth. Cull and Dedup start a thread and set nothing before. Rank, People and Finish set `running` under `_run_lock` before their thread starts, so that no search starts next to Rank and no face data is deleted. Only Finish asks whether something runs (`finish_problem`: Rank or a search), and answers 400. `api_run` remembers the folder and adds it to the recent folders before it looks at the step, so even an unknown step leaves a trace.
- **The step's entry.** `_initial_state()` lists the fields of each step's entry in the session. Each `run_…` function lists them again in the `s.update({...})` at its start, and these second lists add `cancel`, `complete`, `src_folder` and `outdated`, which the first ones don't have. So the code reads them with `.get()`.
- **Stopping.** `api_stop` sets `cancel` in the entry. Each `run_…` function sets it back to false when its thread begins, except `run_rank`: there `api_run` does it before the model is loaded, since an earlier fix for a Stop that was lost while the model loaded or while Rank waited for `_ranking_lock`.
- **Ending.** Each `run_…` function ends with the same `except Stopped`, `except Exception` (log, `status = "Error: …"`) and `finally: running = False`. A step that has nothing to do leaves with `return` in the middle (`_narrow` found no photo in the dates; Dedup found no images).
- **The page.** `startStep` sets `runningStep`, `runFolder` and the Stop button, and posts. On an `error` in the answer, `refuseStep` puts the page back. `poll` asks for the progress until `running` is false, and then lets God Mode go on, whatever happened.
- **Tests.** Five fixtures of `tests/conftest.py` and five other tests call a `run_…` function directly, and several tests write `cancel` themselves. The fixture `threads` holds every thread before its first line.

Constraints: Python 3.9. One process and threads. The session is only in memory. `curator/` is not touched, so it still knows neither Flask nor the page. No test runs the page's script.

## Goals / Non-Goals

**Goals:**
- `running` and `cancel` of a step are written by the code that starts and ends steps, and nowhere else.
- No field of a step's entry is created while the app runs.
- Nothing decides from the text of a status whether a step succeeded.
- A new step is covered by the tests of starting and ending without a new test.

**Non-Goals:**
- No queue of steps and no object for a run.
- No change to export, installing the model and reading dates. They keep their own `running`, `cancel` and locks, and get no `outcome`.
- No new rule on the server about which step may build on which. `_culled_names`, `_usable_dedup` and `range_from` stay as they are.
- No change of a status text.
- The page doesn't ask the app what is running when it loads. It only learns it from a refused start.
- No file for this code yet. It stays in `photo_curator.py`, written so that it can move as a whole later.

## Decisions

### 1. One list of the steps

The steps are defined once in the app, as the keys of the table that names the function for each step's entry (decision 2). `STEPS` is the tuple of these keys: `cull`, `dedup`, `rank`, `finish`, `people`. The start function, `api_stop`, `api_progress` and the check in `api_delete_people` use it, and `STEPS` in `tests/step_helpers.py` reads it instead of repeating it. `api_stop` still also accepts `export` and `install`.

*Alternative:* derive the list from the session's keys. Rejected: `dates`, `export` and `install` are entries too, and are not steps.

### 2. One function per step returns its complete entry

Each step gets a function that returns a new entry with every field that any code reads or writes. All five have `running`, `cancel`, `outcome`, `started_for`, `progress`, `status`, `photos`, `range` and `src_folder`. `started_for` is the folder that the running step was started for. It is not the same as `src_folder`, the folder that the results are from: while a model is loaded, the last results are still there, and `src_folder` belongs to them. Cull, Dedup and Rank have `complete`, Dedup has `outdated`, and each has its own results as today. `_initial_state()` calls these functions, and so does the start. `reset_state()` stays what the tests' fixture calls. The `.get()` calls for these fields become plain reads.

`api_delete_people` uses People's function instead of its own list of fields.

*Alternative:* one dictionary of defaults per step, copied. Rejected: the entries hold sets, lists and `_no_search()`, which must be new each time. A function makes that obvious.

### 3. One function starts every step, in a fixed order

`api_run` keeps what belongs to a request: it reads it, calls, and answers. Everything else is one function for all steps, which gets the settings as a plain dictionary and doesn't know Flask. What differs between the steps is in one function next to it: it remembers what the request says, and returns what the thread has to call and which models that needs.

1. **Refuse or claim**, under one lock. If the entry of any step in `STEPS` has `running`, answer 409 (decision 5). Otherwise do what today's code does before a start, in today's order and with today's answers: check the range, remember the folder and add it to the recent folders (not for Finish), take the options (Rank and Finish), ask `finish_problem` (Finish). Read the arguments of the step; for Finish, also take the copy of the ranking and the names of the TOP N, so that the search is for the selection in its request. If all of that passes, claim: `running = True`, `cancel = False`, `outcome = None` and `started_for` in the step's entry. Then release the lock.
2. **Load what is slow**: the models, where the step needs any. If loading is refused (`ModelError`), release the claim and answer 400 with today's text. Releasing puts the four fields of the claim back as they were, also `outcome`, because it belongs to the last results, which are still there.
3. **Empty the entry**: replace everything in the step's entry with a new one from decision 2, except the four fields of the claim. For Rank this happens under `_ranking_lock`, together with emptying `excluded` and `taken_out`, as `run_rank` does today. So the answer to a start of Rank now waits until a request that reads the last ranking is done; before, the thread waited for it.
4. **Start the thread.**

The lock is today's `_run_lock`, which `api_delete_people` already holds while it checks that nothing runs. It is held only for step 1. So a second start never waits for a model or for `_ranking_lock`: it is refused at once.

If anything between the claim and the started thread raises, the claim is released before the error goes on. If the entry was already emptied by then, `outcome` stays `None`: there is nothing left that it could be about. Otherwise one unexpected error would make the app refuse every start until it is restarted.

The checks that need nothing from the session stay before the function and answer as today: an unknown step (404), a folder that can't be used (400), a data folder that can't be opened (500). They stay in today's order. The unknown step is now recognised before the range is checked and the folder is remembered.

**Why the claim and the emptying are two steps.** Claiming before loading is what keeps a Stop that comes while a model loads: from then on `cancel` is only set by a request to stop. Emptying must come after loading, because a start that is refused for a missing model has to leave the last results as they were: the page relies on that ("the run never started, so the ranking is as before"). Emptying keeps `cancel`, so the Stop survives it too.

*Alternative:* empty and claim at once, and put the old entry back when loading is refused. Rejected: for the time of loading, every request would see an empty ranking, and a Stop in that time would have to be carried over by hand.

*Alternative:* a queue, or an object per run that each write checks. Rejected: once a second start is refused under one lock, two runs can't exist, so there is nothing for such an object to guard.

### 4. One wrapper ends every step

A context manager around the body of each `run_…` function:

- `Stopped` → `outcome = 'stopped'`.
- another `Exception` → logged with the step's name, `status = "Error: …"`, `outcome = 'failed'`.
- neither → `outcome = 'finished'`, also after an early `return`.
- always, last: `running = False`. The outcome is written first, and `api_progress` reads `running` first, so that a request that sees the step ended also sees how.

The five copies of this ending go, and so does every `cancel = False` in a `run_…` function and the special case for Rank in `api_run`.

`complete` is not touched by the wrapper. Each step sets it where it does today, so an early `return` leaves it false, and Rank sets it before it scores the photos that are left out. `outcome` and `complete` are different facts: the first is for the page and God Mode, the second for the next step.

*Alternative:* derive `complete` from `outcome == 'finished'`. Rejected: a Cull without a photo in the selected dates would then count as complete, and a Dedup started after it would use an empty list instead of the folder.

*Alternative:* a decorator. A context manager is enough, and keeps the arguments of the `run_…` functions visible.

### 5. The refusal

HTTP 409 with `{"error": …, "running": <step>, "folder": <its folder>}`. `folder` is `started_for` of the running step's entry, so for Finish the folder of its ranking. `src_folder` would be wrong while the running step still loads a model: it names the folder of the last results then. The text names the step and keeps the words of today's refusal in Finish: "… is still running. Wait for it, or stop it first".

409 is what a second export already gets. The branch of `finish_problem` about Rank or a search that runs can no longer be reached from a start and is removed. What `finish_problem` says otherwise stays.

The refusal is the first thing under the lock, before the range and the options are looked at. So a request that would also be refused for another reason gets the 409, which is the answer that the page can act on.

### 6. `outcome` in the progress

`api_progress` adds `outcome` to the answers of the five steps: `null`, `'finished'`, `'stopped'` or `'failed'`. It is `null` whenever the answer says `running`, also if the step ends while the answer is made. The answers for `dates`, `export` and `install` don't change.

### 7. The page

- **A refused start that names a running step** (`startStep`, `refuseStep`): the page does what `refuseStep` does for the step that was not started (the message, the results as before, God Mode told to stop), but instead of showing the refused step again, `joinStep` follows the running one: `activateStep(d.running)`, then what `startStep` also does for a step that begins (`showRunning`: `runningStep`, `runFolder = d.folder`, the progress bar, the Stop button), and the existing `poll(d.running)`. The order matters, because `activateStep` hides the progress bar. If the folder is not the chosen one, the message names it. The page recognises the case by the status 409 of the answer.
- The page's chosen folder is not changed. If it differs from `runFolder` when the step ends, `poll` puts the page back with `activateStep`, as it did before only for Rank and Finish. It does that for every step that was followed, and also sets the numbers of that step back to 0. A Cull, Dedup or People that the page started itself still shows its results when another folder was chosen meanwhile, as before.
- A page that follows a step doesn't send its own options (N, the weights, the switches), neither when it begins to follow nor when the step ends. The answers to `/api/progress` have the selection as the app holds it. Sending them would hide the suggestions that the search has just found, and select another TOP N. `optionsSent` says whether the app has the options of this page. If not, an export leaves out N, so that the app exports what it holds.
- `refuseStep` now also puts back what the page knows about the last Cull and People, not only the ranking, and shows their results again. Else a Cull that was refused would look as if its results were gone.
- If the running step is Finish, the page takes its folder as the ranked one, since a search only runs for that. So the TOP N and the export are there when it ends.
- `runCoverage` can't be known for a step that this page didn't start, so it is off then. Whether Rank has found the faces of the folder follows from its answer: then `coverage` says that it is applied.
- **`poll`** passes `d.outcome` to God Mode when the step ended.
- **`godRun`** goes on only if the step's outcome is `finished`. After `failed` it stops and says which step failed, with the status as the reason; the status also stays in the progress line. After `stopped` without the user having stopped God Mode itself, it says that the step was stopped. The message "God mode complete" only appears when every step finished. A stop by the God Mode button and a refused start behave as today.

### 8. Tests that call a step directly

A `run_…` function no longer empties its entry or resets `cancel`, so a test that calls one directly would see the results of the run before. `tests/step_helpers.py` gets one helper that does what the start function does, without a request and without a thread: claim, empty, call. The five fixtures of `tests/conftest.py` and the tests that call a `run_…` function use it. `tests/benchmark.py` does the same by itself, because it can also time an earlier version of the app. Where a test wrote `cancel = False` to imitate `api_run`, the line goes. Where it writes `cancel = True` to imitate a Stop, it stays or becomes a request to `/api/stop`.

`test_a_search_for_an_earlier_ranking` started Rank for another folder during a search. That is refused now, so the test expects the refusal, and ranks the other folder after the search.

Tests that mean "did it succeed" read `outcome`. Tests that check a text keep doing so.

### 9. A rule that keeps it so

`tests/test_architecture.py` gets a rule: in the page's Python, `threading.Thread(` appears only in the function that starts a step and in `api_dates`, `api_install_people` and `api_export`. A route that starts a thread of its own fails it, with a message that says where threads may start.

A second rule looks at who writes `running` and `cancel`: for a step only `claim` and `_ending`, and `api_stop` for `cancel`. The functions of an export, the installation and reading dates have their own.

### Earlier decisions that this replaces

- **add-finish-step, decision 4** ("Looking for improvements is a step of its own") says that a search is refused "if Rank or the search is running". It is now refused while any step runs, with 409 instead of 400.
- **add-finish-step, decision 8** ("God Mode") says that God Mode runs Cull, Dedup and Rank and then opens Finish, and that it stays where the user stops it. It now also stays in a step that failed, and goes on only after a step that finished.
- **parallel-analysis**, under its risks, accepts that two steps can be started at once, for example in two tabs. That is no longer possible.
- **people-coverage, decision 7** ("Rank does the extra work") says that the models are loaded before the thread starts, so that a missing model refuses the run. That holds, with one addition: the step is claimed before the models are loaded.

The index of decisions in `ARCHITECTURE.md` gets a line for this change that names these. `ARCHITECTURE.md` also gets a new part, "Starting and ending a step": the list of steps, the order of a start, what the wrapper guarantees, `outcome` next to `complete`, and what `_run_lock` and `_ranking_lock` protect. Its opening sentence and the line about it in `AGENTS.md` are extended to match.

### What it means for the two front ends

- **The page**: everything above.
- **The command line**: nothing. `curator/cli.py` and `pipeline.run` don't use the session, the start function or the wrapper. A `run` next to a step of the page is two processes on one store, as today. The selection of both front ends stays the same, because nothing in `curator/` changes; the tests that compare them keep running.

## Risks / Trade-offs

- **[The page change is JavaScript that no test runs]** → It is a few lines in four functions. The checks of `tests/test_architecture.py` (the script parses, its addresses are routes, its ids exist) run, and each case is tried by hand in the demo (`tests/demo.py`); the tasks list the cases.
- **[A claim that is never released blocks every start]** → The wrapper releases it in a `finally`, and the start function releases it for every error before the thread runs. A test raises an unexpected error while a model loads, and expects the next start to work.
- **[A thread that never ends blocks every start]** → As today for the same step's results, but now for all steps. Stop still reaches it, and a restart clears it. Accepted: two steps on one session were worse.
- **[A client that relied on 400 for Finish gets 409]** → The page is the only known client, and it only reads `error`. The two tests that expect 400 change.
- **[Tests that reused an entry without emptying it]** → The helper of decision 8 empties it as the app does. The whole suite shows what else relied on the old order.
- **[A followed step of another folder shows that folder's photos while the page has another one chosen]** → The message names the step and the folder, and when the step ends, `poll` puts the page back to the chosen folder.
- **[A page that joins a step has its own options]** → N, the weights and the switches of a reloaded page are the defaults. While it follows a step and when the step ends, it shows what the app holds, although its own controls say something else. It sends its options with the next request that has them, for example when the user changes one or opens Rank or Finish. Suggestions that were found then only show after they are switched on, without a new search. That is so for every reloaded page today; restoring the options is a separate change.
- **[While a model loads, the progress still has the last status]** → The results of the last run are still there too. It only shows on a page that joins in that moment, and ends when the step begins.
- **[Following needs a press on Start]** → A reloaded page doesn't show a running step by itself. Accepted here; restoring a reloaded page is a separate change.

## Migration Plan

No saved data changes, so there is nothing to upgrade. Going back is reverting the commits. The order of the work, so that each commit passes all tests:

1. Tests only: record the answers that are not recorded yet.
2. Move without changing: the list of steps, the functions for the entries, the ending as a wrapper.
3. Change: the start function with the refusal, `outcome`, and the page.
4. Add: the rule about threads, and the documents.
