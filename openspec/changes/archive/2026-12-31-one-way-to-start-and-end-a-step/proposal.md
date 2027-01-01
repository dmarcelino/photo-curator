# Proposal

## Why

Each of the five steps that the page starts (Cull, Dedup, Rank, Finish and People) has its own code for starting, stopping and ending, and the five copies have drifted apart:

- A second step can start while one runs, for example from a reloaded page or a second window. Both then change the same session. Only Finish refuses, and only while Rank or a search runs.
- A Stop that comes right after Start is kept only by Rank. The other four reset the request when their thread begins, and then go through all photos.
- Only the text of the status says that a step failed. God Mode doesn't read it, so after a failed Cull it goes on with Dedup and Rank, and ends with "God mode complete".

Starting and ending get one implementation, so that the three defects are fixed for all steps at once, and a later fix can't reach one step of five.

## What Changes

- **A second start is refused.** While one of Cull, Dedup, Rank, Finish or People runs, a request to start any of them is answered with HTTP 409 and the fields `error`, `running` (the step that runs) and `folder` (its folder). Nothing in the session or in the recent folders is changed by such a request. Export, installing the model for People and reading the dates of a folder stay independent: they run next to a step as today.
- **The page follows the running step** after such a refusal: it opens that step, shows its progress and its Stop button. A reloaded page whose user presses Start is therefore no longer stuck.
- **Every step says how it ended.** `/api/progress/<step>` for the five steps gets a new field `outcome`: `finished`, `stopped` or `failed`, and `null` before the step has run and while it runs. No field is removed, and the status texts stay as they are.
- **`complete` keeps its meaning** inside the app: whether a step's results can be built on. It is a different fact. A Cull that finds no photo in the selected dates ends as `finished` without being complete, and a Rank that is stopped while it scores the photos that are left out ends as `stopped` although its TOP N is complete.
- **A Stop right after Start is kept for every step**, not only for Rank: also while the app still loads a model, and before the step has begun with the first photo.
- **God Mode goes on only after a step that finished.** After a step that failed, it stops and says which step failed and why. It also stops when a step was stopped from somewhere else, or when the app refuses to start a step.
- **BREAKING** for a client other than the page (none is known): Finish started while Rank or a search runs is refused with 409 instead of 400. The message still says that something is still running.
- Not changed: Dedup or Rank started by hand after an incomplete Cull still use the whole folder. Rank still empties the last ranking before it begins, and a refused start still leaves the last results as they were.
- The command line is not affected. `run` and the other commands don't start steps through the page's API and have no session. They keep their own way of stopping (Ctrl-C) and of reporting a failure (the exit code).

## Capabilities

### New Capabilities
- `step-control`: how the page's steps are started, stopped and ended: one at a time, a Stop that is never lost, and an answer that says how a step ended.

### Modified Capabilities
- `finish-step`: the requirement "God Mode ends in Finish" says that God Mode goes on to Finish after ranking. It now does so only after a Rank that finished, and the requirement says what happens after a step that failed.

## Impact

- **Code, the page's Python** (`photo_curator.py`): `api_run`, `_start_finish`, `api_stop`, `api_progress`, `finish_problem`, the five functions that run a step (`run_cull`, `run_dedup`, `run_rank`, `run_finish`, `run_people`) and `_initial_state`. They get one function that starts a step, one wrapper that ends it, one function per step for its entry in the session, and one list of the steps.
- **Code, the page's script**: `startStep`, `refuseStep`, `poll` and `godRun`.
- **API**: `/api/run/<step>` can answer 409 with `error`, `running` and `folder`. `/api/progress/<step>` gets `outcome` for `cull`, `dedup`, `rank`, `finish` and `people`. The answers for `dates`, `export` and `install` are unchanged.
- **Core** (`curator/`): no change. Both front ends still select the same photos, because nothing about measuring or deciding changes.
- **Tests**: the fixtures and tests that call a step's function directly or write `cancel` themselves; the tests that expect 400 for a Finish started while something runs; `packaging/smoke_test.py`, which reads the start of a status.
- **Saved data**: none. The session is lost on a restart, as today. Nothing new is saved about faces.
- **Dependencies**: none.
- **Documents**: `ARCHITECTURE.md` gets a part about starting and ending a step, and its index of decisions is updated. `AGENTS.md` loses the trap about separate code for each step. `README.md` says in its part about God Mode that it stops after a failed step.
