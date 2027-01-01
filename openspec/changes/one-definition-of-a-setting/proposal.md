# Proposal

## Why

The default and the limits of a setting are written in three places: `Settings` in `curator/pipeline.py` has the defaults, `curator/cli.py` has the limits as constants, and the page's script has both once more as literals in its markup and variables. A test compares them with regular expressions. The page's server has neither: it takes what a request says. A TOP N of −1 or 100000, a weight that is not a number, a strictness of 99 or a file type that doesn't exist are used, or end in an answer that is not JSON, and a strictness of 0 silently becomes 1.0. A folder that doesn't exist and a request without a folder start a step. The command line refuses every one of these.

The app also holds only half of the settings. The weights, TOP N, the three switches and how alike faces must be are six separate keys of what the app remembers; strictness, adaptive thresholds, quality rescue, similarity, the file type and the RAW+JPG pairs exist only in the page, and only in the request that starts a step, under names that depend on the step (`opt` is the strictness for Cull and the similarity for Dedup). So a reloaded page shows the first six as they were and the other six at their defaults.

## What Changes

Each item says whether a user can see a difference, and what it means for `python -m curator run`.

**One definition**

1. **The limits move next to the defaults**, into one table in `curator/pipeline.py`, with one function that makes a valid `Settings` from the held one and the values of a request, or says why not. The command line keeps its options, its messages and its exit codes, and takes the limits from the table. The page's Python uses the function. The page's script gets the defaults and limits from the app when the page is made, as it gets the export profiles, and keeps no copy. Not visible. *Command line:* no change of behaviour.

**The app holds all twelve settings, in one value**

2. **One settings value in the session** replaces the six keys, and also holds strictness, adaptive thresholds, quality rescue, similarity, the file type and the RAW+JPG pairs. Every start of a step takes the settings of its request, not only Rank and Finish. Each step runs with the whole value. Not visible by itself; the results are the same.
3. **The requests name each setting.** `opt` becomes `strictness` and `similarity`, `ftype` becomes `type`, and `pair` becomes `pairs`: the names that the command line's result has. The old names are no longer read. **BREAKING** for a program that sends them; the page is the only client and changes with the app.
4. **`GET /api/state` has twelve options**, and a loaded page shows them all. Visible: after a reload, and in a second window, Cull shows the strictness and the two switches, Dedup the similarity and the pair setting, and the file type is the chosen one. A change of one of these reaches the app at once, as a change of TOP N does, so a reload shows it without a start. This replaces the sentence that a reload brings back their defaults.

**Invalid requests**

5. **A request with an invalid value is refused with HTTP 400 and a reason as JSON, and changes nothing**, also not with its valid values. This holds for a start and for a change of the selection. Visible only to a program other than the page, whose controls can't make such values. A setting that a request doesn't name keeps its value; that is new for the weights, where a missing weight became the default.
6. **A folder that doesn't exist, and a request without a folder, are refused** with 400, where the app started a step for nothing, or for the folder it was started in. Visible: a typed folder with a mistake says so at Start.
7. **A request is checked before the app looks whether a step runs.** An unknown step gets 404 and an invalid folder or setting 400 also while a step runs, and only a valid request gets the 409 that names the running step. Today an invalid value gets 409 then. Visible only to another program. The dates of a request stay as they are: whether they count depends on the earlier steps, so they are checked once the step is claimed.

**Two windows**

8. **A request that the user didn't cause sends only what was changed in that window.** Today a window that merely opens Rank sends all its options, and so puts back values that another window changed since. Now the request that asks for the selection has only the settings that the user changed there, and its answer has the app's settings, which the page takes. Start, God Mode and the export go on sending everything that the window shows. Visible with two windows.

**Not in this change:** a result that records the settings it was made with, and a Rank that notices a Dedup made with another file type or pair setting; Dedup's count of photos it couldn't read; the status of a step that ends with something that is no error of the usual kind; other spellings of the same folder. They are the second half of this work and come as a change of their own. Also not: the selected dates and the last lists of Cull and People after a reload, and a folder that was only typed.

## Capabilities

### New Capabilities

- `settings`: what the user can set, each setting's default and limits, that the page and the command line have the same ones, and what the app does with a value that is outside them.

### Modified Capabilities

- `step-control`:
  - "One step at a time" is modified: an invalid request is refused for what is wrong with it, also while a step runs.
  - "A step runs with the settings that the user set" is modified: the app holds the settings, and a reload shows them in place of the defaults.
  - "The app says what it holds" is modified: the options are twelve.
  - "A loaded page shows what the app holds" is modified: scenarios for the settings of Cull and Dedup and for the file type.
  - New requirements: a photo folder that can't be used is refused before anything starts; a window sends only what was changed in it.
- `command-line`: "Same settings and results as the page" is modified: it also says that the limits are the same.

## Impact

- **Code, the core** (`curator/pipeline.py`): the table, the function, and what the page gets. `curator/cli.py`: its four limit constants and its check of the file type go, and the options take both from the table. `curator/folders.py`: `folder_problem` also refuses no folder and a folder that doesn't exist.
- **Code, the page's Python** (`photo_curator.py`): `_initial_state`, `_take_options`, `_options`, `_asked`, `api_run`, `api_weights`, `api_export` (where it reads the held N), `finish_problem`, `with_people`, `build_topn` and the other readers of the six keys, the five `run_…` functions, which take the settings value, and `index`, which passes the definition to the template.
- **Code, the page** (`web/templates/page.html`, `web/static/page.js`): one more constant; `settingsHTML`, `renderWeights`, `renderSettings`, `chosenOptions`, `takeState`, `selectAgain`, `startStep`, `setupFilterBar` and the variables of the settings.
- **API**: the names in the request of `/api/run/<step>`; six more fields in `options` of `/api/state`; one more field, `options`, in the answer of `/api/weights`; more requests answered with 400. No path or method changes, and no field is removed.
- **Stored data**: none. The settings are in memory and are forgotten when the app closes, as before.
- **Dependencies**: none added.
- **Documents**: `README.md` (what a reload shows), `ARCHITECTURE.md` (the index of decisions, what the script copies, the locks), `AGENTS.md` (where a new setting goes).
- **Tests**: the 21 expected failures of `tests/test_invalid_requests.py` become passing tests; `tests/test_state_answer.py`, the shape test in `tests/test_answers.py`, the test of the page's defaults in `tests/test_cli.py`, the fixtures and helpers that start a step or call a `run_…` function, the lines that read the six keys, and `tests/browser_smoke.py`.
