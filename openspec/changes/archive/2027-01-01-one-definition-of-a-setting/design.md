# Design

## Context

See `proposal.md` for the reasons. What the code does today, as far as it shapes the approach:

- **Defaults.** `Settings` in `curator/pipeline.py` is a frozen dataclass with a default for each field. `alike` takes its default from `faces.CURRENT` when the module is imported, while the page's Python and the command line read `faces.CURRENT.alike` when they need it, because the tests replace `faces.CURRENT` by a prepared entry.
- **Limits.** `curator/cli.py` has `STRICTNESS`, `SIMILARITY`, `WEIGHT` and `TOP`, a function `_file_type`, the list `['both', 'raw', 'jpg']`, and takes the limits of `alike` from `faces.CURRENT.alike_range`. The page has them as literals: `min`, `max` and `value` in `settingsHTML()` and `renderWeights()`, `checked` on two switches, `DEFAULTS` for the weights, `topn=50`, `cullType='all'`, `pairMode='both'`, and `n>=1&&n<=500`. `tests/test_cli.py::test_the_defaults_and_ranges_are_those_of_the_page` compares the two with regular expressions.
- **The session.** `_initial_state()` has the keys `weights`, `topn`, `people_coverage`, `alike`, `suggest_crops` and `suggest_brighter`. `_take_options(data)` writes them one by one, with `float()`, `int()` and `bool()`, and checks only `alike`. Only a start of Rank or Finish and `/api/weights` call it. A weight that a request doesn't name becomes the default.
- **A start.** `api_run` checks the folder with `folder_problem`, which says nothing about no folder or a missing one, then opens the saved data, then the name of the step, then calls `start_step`. Everything else is read in `_asked`, under `_run_lock`, after the 409: `opt` (with `or 1.0` and `or 0.8`), `adaptive`, `rescue`, `ftype`, `pair`, the dates, and for Rank and Finish the options. It writes the chosen folder and the recent folders before it has read the options.
- **The workers.** `run_cull(folder, strictness, adaptive, rescue_on)`, `run_dedup(folder, threshold, ftype, pair)`, `run_rank(folder, ftype, pair, model)`, `run_finish(ranking, names, finder, body_model, look_for_brighter)` and `run_people(folder, entry, model)` each make a `Settings` from their arguments and the range of dates of their entry. Finish and People use `Settings()`.
- **The page.** `chosenOptions()` has the six options, `takeState()` takes them from `/api/state`, and `changedHere` has the names that the user changed in this window and that the app doesn't have yet, each weight on its own. `selectAgain()` sends all six to `/api/weights`, also when nothing was changed, for example when Rank is opened. `startStep()` sends `opt`, `adaptive`, `rescue`, `ftype` and `pair` with values that depend on the step (a Cull gets `ftype: 'all'`, a Rank gets `opt: 0`). `setupFilterBar()` puts the file type back to `all` when the loaded photos don't have it, which is always so right after a reload.

Constraints: Python 3.9; `curator/` knows neither Flask nor the page; a module of `curator/` imports only from lower levels; the results of the steps, the command line's output and exit codes, and every path, method and field of the answers stay, except where this design says so.

## Goals / Non-Goals

**Goals:**
- A default or a limit is written once, and changing it there changes the page's controls, the page's server and the command line.
- The app holds all twelve settings in one value, and a loaded page shows them.
- A request that is wrong by itself is refused before anything changes, with the same answer whether a step runs or not.
- A window that only asks doesn't overwrite what another window set.

**Non-Goals:**
- A result that records its settings, a Dedup that counts as outdated after another file type or pair setting, Dedup's count of unread photos, the status of a step that ends with something that is no `Exception`, and other spellings of a folder. They are the second half of this work.
- The start lock's own logic: what `claim` refuses, and when.
- The three functions that draw a gallery.
- The selected dates and the last lists of Cull and People after a reload, and a folder that was only typed.
- A ranking that another window replaced while this window was open all along.
- One check of a value shared by the command line's parser: it keeps `argparse` and its own messages.
- Saving the settings. They are forgotten when the app closes, as the six are today.

## Decisions

### 1. The definition is a table in `curator/pipeline.py`, next to `Settings`

`SETTINGS` has one line for each setting that a request or an option of the command line can set by a value with limits: `strictness`, `adaptive`, `rescue`, `similarity`, `type`, `pairs`, `weights`, `top`, `people_coverage`, `alike`, `suggest_crops`, `suggest_brighter`. A line is a small frozen dataclass:

| Part | What it is |
|---|---|
| `name` | the field of `Settings` |
| `kind` | `number`, `whole`, `switch`, `choice`, `file type` or `weights` |
| `limits` | for a number: the lowest and the highest value, both allowed |
| `choices` | for a choice: the allowed values |
| `asked_as` | its name in a request and in an answer, if that is not `name`. Only `top` has one: `topn` |
| `label` | how a message calls it: "Strictness", "TOP N", "How alike" |

The **default** is not in the line. It stays where it is, as the default of the field in `Settings`, so that it is written once. Three functions go with the table, all in `pipeline.py`:

- `defaults()` returns `Settings(alike=faces.CURRENT.alike)`.
- `limits_of(name)` returns the limits of a number. For `alike` it reads `faces.CURRENT.alike_range` when it is called.
- `described()` returns what the page needs, as plain values: for each setting, by its name in a request, its default and, where it has them, `min` and `max` or `choices`. For the weights, the default is the five weights, and `min` and `max` are those of one weight.

`alike` is the reason for the two functions: its default and limits belong to the model in use, and a test, or a later version, can replace that entry after the module was imported. A table with the numbers in it would keep the ones from the import.

The file types that `ext:` can name move from `cli._file_type` to a function here, which gives the normal form of a file type (lower case) or nothing.

*Why here.* `Settings` is here, and the limits belong next to the defaults. `pipeline` is level 5 and already imports `faces` (for `alike`) and can import `images` (for the formats); `cli` is above it and the page's Python above both. *Why not a module of its own:* it would need `faces`, so it would be level 5, and `pipeline`, which can't import from its own level, would have to move up with `cli` and `__main__`: three changed levels for one table. *Why not a deciding module:* those may import nothing that can read a file, and `faces` can. The rule that matters is kept by a test instead: the new functions open nothing (task 1.4).

*Undo:* move the table and its functions to another module; the three users import one name each.

The fields `profile`, `start` and `end` of `Settings` have no line. The export's request names the profile and checks it against the list of profiles, and the dates have their own check and their own place in the session (the range of each step). A test fails for a field of `Settings` that is neither in the table nor one of these three.

### 2. One function makes the new value

```
changed(held, asked) -> (Settings, None) or (None, why)
```

`held` is a `Settings`, and `asked` a mapping with the names of a request. For each line of the table whose name `asked` has, the value is checked and put in place of the held one. A name that `asked` doesn't have keeps the held value. For `weights`, `asked` gives some or all of the five by name, and each one that it doesn't give keeps its held value. Names that are no setting are not looked at: a request also has `folder`, `start`, `end`, `profile` and `output`. The function opens nothing, changes nothing and raises nothing for any value that JSON can carry.

What counts as valid:

| Kind | Valid | Kept as |
|---|---|---|
| `number` | a number, not a switch and not text, within the limits. "Not a number" fails the comparison, as on the command line | `float` |
| `whole` | the same, and without a fraction (`7` and `7.0`) | `int` |
| `switch` | true or false | `bool` |
| `choice` | one of the choices | text |
| `file type` | text that is `all`, `raw`, `jpg`, `heic` or `ext:` with a known format, in any case | lower case |
| `weights` | an object whose names are all weights, each value a whole number within the limits | `int` for each |

`null` is not valid for any of them. Today `int()`, `float()` and `bool()` also take text such as `"7"` and anything for a switch. The page sends numbers and true or false, so nothing that it sends is refused. *Undo:* accept text in the two number kinds, in one place.

The reasons:

| What is wrong | `why` |
|---|---|
| a number | `<label> must be from <low> to <high>` |
| a whole number | `<label> must be a whole number from <low> to <high>` |
| a switch | `<label> must be true or false` |
| a choice | `<label> must be one of: both, raw, jpg` |
| the file type | `The file type must be all, raw, jpg, heic or a format such as ext:nef` |
| the weights, as a whole | `The weights must be given by name, with: aesthetic, composition, technical, sharpness, color` |
| one weight | `The weight of <name> must be a whole number from 0 to 50` |

With the label "How alike", the first line is the message that the app has today for `alike` ("How alike must be from 0.3 to 0.6"), which tests pin. The command line's messages name the value that was typed ("99 is not a number from 0.6 to 1.6"), because `argparse` puts the option in front. They stay word for word: the command line takes the limits and the file types from the table, and keeps `_number`, `_weight` and its own sentence for the file type. So there are two sentences for one limit, but one limit. A table of bad values that is sent to both proves that they refuse the same ones (task 3.7).

*Alternative:* let the command line call `changed()` too. Its messages and their order would change, which is to be preserved.

### 3. One value in the session

`state['settings']` is a `Settings`, made by `pipeline.defaults()` in `_initial_state()`. It replaces the keys `weights`, `topn`, `people_coverage`, `alike`, `suggest_crops` and `suggest_brighter`. It is frozen: a change puts a new value in its place, and a reader takes the value once and reads all its fields from that (`build_topn`, `with_people`, `who_appears`, `improvements_of` and the others that read two keys today). Its `start`, `end` and `profile` stay at their defaults: the range of dates is in each step's entry, where the app decides which one applies, and the export's request names the profile.

`_take_options(data)` keeps its name and becomes the one place where the page's Python calls `changed()`: it returns `changed(state['settings'], data)`, and writes nothing. `_put_options(data)` applies a request: under a new lock, `_settings_lock`, it calls `_take_options(data)` and, if there is no problem, puts the new value into `state`. It returns the new value, or raises `Refused` with the reason.

*Why a lock.* One value in place of six keys means read, build, write. Two requests at once that each change another setting would otherwise lose one change, which matters now that a window sends only what was changed in it (decision 8). The lock is held for that moment only, and nothing else is locked while it is held. `claim` holds `_run_lock` when `_asked` calls `_put_options`, so the order is always `_run_lock`, then `_settings_lock`.

*Undo:* revert the commits of task group 3. The table and the command line of task groups 1 and 2 don't depend on it.

### 4. What a request is checked for, and when

`api_run` does this, in this order:

| Step | Refused with | Reason |
|---|---|---|
| 1. The name of the step | 404 | `bad step`, as today. First, so that an unknown step without a folder still gets 404 |
| 2. The folder, with `folder_problem` | 400 | see decision 5 |
| 3. The settings, with `_take_options(data)`, whose value is dropped | 400 | a reason of decision 2 |
| 4. The saved data can be opened | 500 | as today. After the folder, because opening creates the data folder |
| 5. `start_step`: `claim` under `_run_lock` | 409 | a step runs, as today |
| 6. Still under the lock, in `_asked`: the dates, if no earlier step replaces them; for Finish, `finish_problem` | 400 | as today |
| 7. Still under the lock: `_put_options(data)`, then the chosen folder and the recent folders | | |
| 8. After the lock: the models | 400 | as today |

Steps 1 to 3 need nothing from the session, so they give the same answer whether a step runs or not. Step 7 runs the same function again, on the value that the app holds at that moment, which can be another one than at step 3 if a second window changed something in between. It can't fail then for a value that passed at step 3, because a value is valid or not by itself. If it does (the limits of `alike` changed in between, which only a test can do), the start is refused with 400 and nothing is written.

What changes for a caller:

- An invalid `alike` while a step runs gets 400, where it got 409.
- `finish_problem` gets the new settings as an argument, because it asks whether a kind of suggestion is switched on. A search that is refused there ("Rank this folder first") no longer keeps the options of its request. Today it does, because the options are written before the check.
- A Rank that is refused because of its dates no longer writes the chosen folder and the recent folders first.
- A start that is refused at step 8, because a model can't be loaded, keeps the folder and all settings of its request, as today: the switch for People Coverage stays on, and the page shows what is missing.
- The dates stay at step 6. Whether an unreadable date is an error depends on the session: after a complete Cull of the folder, the later steps use Cull's range and don't look at the request's. So a request with such a date gets 409 while a step runs and 400 otherwise, as today. *Alternative:* refuse an unreadable date at step 3 in every case. That would refuse starts that work today, when the page sends dates that an earlier step replaces.

`/api/weights` calls `_put_options(data)` and answers 400 with the reason, or the ranking. It takes no part in the start lock, as today.

`api_export` checks the N in its request with `_take_options` too, so it has the same limits and the same reason as everywhere. Without an N, it uses the held one, and it remembers none. The page sends the N that it shows, which is always within the limits.

### 5. The folder

`folder_problem(folder)` in `curator/folders.py` gets two more answers, before the ones it has:

- `Say which folder`, if the folder is not text or is empty. That is the sentence that `/api/dates` has today for the same case.
- `The photo folder does not exist: <folder>`, if it is no folder. Those are the command line's words.

Only a request without a folder is meant, which is the proven defect: the app then takes the folder it was started in. A folder that exists and has no photos still starts a step, which then says that it found no images.

The command line keeps its own lines in `_refusal`, in their order: its check that the folder exists, its check that it can be read, then `folder_problem`. So its messages and their order don't change, and the new answers of `folder_problem` are never reached there. `/api/dates` and `/api/browse` use `folder_problem` too: the dates of a folder that doesn't exist are now refused with 400, where the app read nothing and said so. The page ignores a refusal of the dates, so a folder that is being typed shows no dates, as before.

*Alternative:* a second function only for the page's server. The command line and `/api/dates` would then keep another idea of a usable folder than a start.

### 6. The names in a request and in `/api/state`

A request and the answer use the names of `Settings`, which are also the names in the command line's JSON result, except for the one that exists already under another name:

| Before | Now |
|---|---|
| `opt` in a start of Cull | `strictness` |
| `opt` in a start of Dedup | `similarity` |
| `ftype` | `type` |
| `pair` | `pairs` |
| `adaptive`, `rescue`, `weights`, `people_coverage`, `alike`, `suggest_crops`, `suggest_brighter` | the same |
| `topn` | the same (`top` in `Settings`; the shape test, the spec and the page have `topn`) |

The earlier names are not read any more, and not refused either: they are names that are no setting, like any other. The page and the app are one program and change together. Only tests send the earlier names (`tests/page_helpers.py`, `tests/test_step_inputs.py`, `tests/test_date_range_page.py`, `tests/test_earlier_results.py`, `tests/test_invalid_requests.py`, and `tests/browser_smoke.py` reads them); the command line never did. A test that still sends `opt` fails, because its step then runs with the held value.

*Alternative:* keep `ftype` and `pair`, which are less to change in the tests. Then three settings would have two names each, and the table would say so for ever. *Undo:* give the two lines an `asked_as`.

`_options()` is built from the table: `{its name in a request: its value}` for every line. So `/api/state` has twelve options, and an option can't be held and missing in the answer.

### 7. The workers take the settings value

`_asked` gives each `run_…` function the value that `_put_options` returned. Each function makes its `Analysis` with that value and the range of its entry: `replace(settings, **s['range'])`.

| Function | Before | Now |
|---|---|---|
| `run_cull` | `folder, strictness, adaptive, rescue_on` | `folder, settings` |
| `run_dedup` | `folder, threshold, ftype, pair` | `folder, settings` |
| `run_rank` | `folder, ftype, pair, model` | `folder, settings, model` |
| `run_finish` | `ranking, names, finder, body_model, look_for_brighter` | `ranking, names, settings, finder, body_model` |
| `run_people` | `folder, entry, model` | `folder, settings, entry, model` |

The results are the same, because each step reads only its own fields: `decide.tiers` reads `strictness`, `adaptive` and `rescue`; Dedup reads `similarity`, and Dedup and Rank read `type` and `pairs` in `decide.without_other_types` and `decide.left_out`; Finish and People read none of the twelve from their `Analysis`. Finish takes no range, as today: its photos are those of the ranking. Which models Finish needs is decided in `_asked` from the same value.

The tests that compare the page with the command line and with recorded values pass unchanged. The fixtures `cull`, `dedup`, `rank`, `finish` and `people`, and three tests that call `run_here` directly, pass the old arguments: they make a `Settings` (task 3.4).

### 8. How the script gets the definition, and what proves that it has no copy

`index()` passes `pipeline.described()` to the template, which makes one more constant next to `PEOPLE` and `PROFILES`: `const SETTINGS=…`. The script fills its variables and the attributes of its controls from it: `min`, `max` and `value` in `settingsHTML()` and `renderWeights()`, the two `checked`, the weights for "Recommended defaults", the first values of `topn`, `strictness`, `adaptive`, `rescue`, `similarity`, the file type, the pairs, the three switches and `alike`, and the limits in the check of the TOP N field. `DEFAULTS` goes. `PEOPLE` keeps only `smallest`; its `alike`, `min` and `max` are in `SETTINGS.alike`.

What stays in the markup: the `step` of each slider, which is how fine the control is and no limit, and the three `<option>` of the pairs with their texts. A test compares their values with the choices of the table.

*Why a constant in the page, and not `/api/state`.* The script draws the settings when it runs, before any answer, and a page that gets no answer has to open with the defaults (the scenario "The app doesn't answer"). The constant is there in both cases, and is made when the page is requested, so it has the `alike` of the model in use.

Three tests together say that there is one copy:

1. **The page has the app's definition.** The constant in the answer to `GET /` is `pipeline.described()`, and with a limit of the table changed for the test (TOP N up to 7), the constant says 7, a request with a TOP N of 8 gets 400, and `run --top 8` ends with exit code 2. This replaces `test_the_defaults_and_ranges_are_those_of_the_page`.
2. **No literal in the script.** In `web/static/page.js` and `web/templates/page.html`, no `min`, `max` or `value` of an `<input>` is a literal number, the two switches of Cull have no literal `checked`, and `DEFAULTS` is gone. This is the regular-expression test, shrunk.
3. **The script uses the constant.** In the browser test, the page is served with other numbers in the constant (another default and other limits for strictness and TOP N, rescue off) while `/api/state` gets no answer: the controls show those numbers. A default written into a variable of the script would show here, which test 2 can't see.

### 9. The page takes, shows and sends twelve settings

- `chosenOptions()` returns all twelve, by their names in a request.
- `takeState()` takes all twelve into the variables, and keeps what is in `changedHere`. The names in `changedHere` are those of a request, with each weight on its own, as today.
- Each of the six controls adds its name to `changedHere` when the user changes it, and the change is sent as a change of TOP N is: with `selectAgain()`, after the same short wait for a slider. So a reload shows it without a start. `alike` is sent in the same way when its slider moves; today it waits for the next request.
- `selectAgain()` draws the ranking of its answer only while the page shows Rank or Finish. Today nothing calls it from another step; from now on a slider in Cull does. The answer of `/api/weights` has the whole ranking also then, which nothing uses. That costs one selection for each pause of a slider. *Alternative:* a route of its own for a change of a setting. It would be one more path for one saved selection of at most 500 photos.
- `startStep()` sends `folder`, the selected dates and `chosenOptions()`: every setting with its real value, whatever the step. The special values per step go (`ftype: 'all'` for Cull, `opt: 0` for Rank).
- **The file type.** `setupFilterBar()` puts the file type back to `all` only when the page has the complete list of a Cull that has finished for the chosen folder, and there is no chip for the type. It runs again when that list arrives, also if no new format came with it. Before that, with no photos or those of a Cull that still runs or was stopped, it keeps the held one, and shows a chip for it also if it is not one of the three that are always there, so that the user sees it and can change it. When it does go back to `all`, that counts as changed in this window, and the app gets it with the next request.
- `autocomplete="off"` stays on every control: the values come from the app, not from the browser.

### 10. Two windows: a request that only asks sends only what was changed

This is done, on top of `changedHere`:

- `selectAgain()` sends only the settings whose names are in `changedHere`: the changed weights inside `weights`, the others by their names. When nothing was changed, the body is empty, and the request only asks for the selection.
- The answer of `/api/weights` gets one more field, `options`, the same object as in `/api/state`. The page takes it as `takeState()` takes the options: what was changed here since the request was sent stays. It draws the settings again only if a value that it shows is now another one, so that a slider is not replaced while it is moved. An answer that is outdated (a newer request is on its way) is not taken.
- During a search for improvements, the names stay in `changedHere`, as today, and are sent again at its end.
- A start of a step, God Mode (which starts steps) and the export send everything. The export calls `selectAgain()` before its own request when the last change hasn't reached the app: that call sends all twelve.

It is small because the three things it needs exist after the rest of this change: the names of what was changed here, a server that keeps what a request doesn't name (also each weight), and a function that takes the app's options without losing what was changed here. *Undo:* let `selectAgain()` send `chosenOptions()` again, and ignore `options` in the answer.

What it doesn't do: a window that was open all along doesn't learn of another window's change until it sends a request, follows a step or is loaded again.

### Earlier decisions that this replaces

- **"The defaults stay in the markup, and each variable takes its first value from its control"** and **"No change in the app or the core"**, decisions 2 and 6 of `keep-settings-across-tabs-and-god-mode`: the defaults come from the app, and the app holds the four settings.
- **"Not restored by this change: strictness, adaptive thresholds, quality rescue, the similarity threshold, the file type and the pair mode"**, item 4 of the proposal of `page-follows-the-app`, and the part of its decision 1 that lists six options: they are restored, and the options are twelve.
- **"The refusal is the first thing under the lock, before the range and the options are looked at"**, decision 5 of `one-way-to-start-and-end-a-step`, and the order of the checks before the lock in its decision 3: the options are now checked before the lock, after the step's name and the folder, so a request with an invalid setting gets 400 and not 409. The range is still looked at after the refusal.
- **"A later change that lets the app hold the six other settings adds them in that function"**, decision 1 of `page-follows-the-app`: done, and the function no longer has a list of names, because it is built from the table.

`ARCHITECTURE.md` gets these in its index of decisions (task 6.3).

### What it means for the two front ends

The page and `python -m curator run` refuse the same values, with their own words. The command line's options, help, messages, exit codes and JSON result don't change. It has no session: it takes its settings only from its options, and doesn't read or change what the app holds.

### Documents

- `README.md`: the sentence that the settings of Cull and Dedup start anew after a reload. Only the selected dates still do.
- `ARCHITECTURE.md`: the index of decisions; the paragraph that says the app doesn't hold the settings of Cull and Dedup; the term TOP N, which names `topn`; a fourth lock.
- `AGENTS.md`: where a new setting goes, within its 60 lines.
- `SECURITY.md`: nothing. Nothing more is stored, and the guard covers the requests as before.

## Risks / Trade-offs

- [A test sends a value that is now refused] → Two tests of `tests/test_finish_step.py` send a weight of 100. With one weight alone, 50 gives the same order: they are changed by hand (task 3.6). The whole suite at the end shows others; each is either a value that the command line refuses too, and the test is corrected, or a mistake in `changed()`.
- [A test relies on a missing weight becoming the default] → The tests that send one weight start from the defaults, so the result is the same. If one doesn't, it says so by failing, and the test then sends all five.
- [The page draws a ranking in the wrong step] → `selectAgain()` was only called where a ranking is shown. Task 4.3 checks each branch of its answer, and the browser test changes the strictness while a ranked folder is open.
- [A slider is replaced while it is moved] → The settings are drawn again only when a shown value changed (decision 10). Checked by hand in the demo with two windows, and in the browser test by a weight that is moved in steps.
- [Every start now sets all settings] → A Cull that is started in a window with an older TOP N puts that TOP N back. That is what "a start sends everything that the window shows" means, and it is what a start of Rank does today.
- [`/api/weights` selects for nothing] → See decision 9. At most one selection for each pause of a slider.
- [The dates of a mistyped folder] → Refused where the app read nothing before. The page shows no dates in both cases.
- [Two sentences for one limit] → The command line's and the server's. One table of bad values tests both.
- [Finish with a folder that was deleted since Rank] → It now says that the folder doesn't exist, where it said to rank the folder first or failed later.

## Migration Plan

Nothing is stored, so nothing is migrated. The app and the page are in one commit for each step of the tasks where a name in a request changes, so no commit has a page that sends names that its app doesn't read. Rollback is reverting the commits, last first.

## Open Questions

None.
