# Design

## Context

See `proposal.md` for the reasons and the list of items. What matters for the approach, in the code as it is:

- **What the app holds.** `state` in `photo_curator.py` has `folder`, `weights`, `topn`, `people_coverage`, `suggest_crops`, `suggest_brighter`, `alike`, the sets `excluded` (removed in Rank) and `taken_out` (removed in Finish), and one entry per step. `_take_options()` writes the six options, from a start of Rank or Finish and from `POST /api/weights`. `folder` is written by Browse (`api_browse`) and by the start of Cull, Dedup, Rank and People (`_asked`), not by typing a path and not by a refused start. A step's entry has `running` and `started_for`, which `claim()` sets together. `ranked_folder()` gives the folder of the last ranking, or `None`.
- **What the app doesn't hold.** Strictness, adaptive thresholds, quality rescue, the similarity threshold, the file type and the pair mode are arguments of one start and are not kept. The selected dates are only on the page; the app keeps the range that each step used.
- **Removed photos.** They are only in memory, in `excluded` and `taken_out`, until the user restores them, Rank starts again (`empty()`) or the app ends. `ranking()` leaves them out of the photos and counts them (`removed`, `taken_out`). Every answer with the ranking has that: `GET /api/progress/rank`, `GET /api/progress/finish`, and the answers to `/api/weights`, `/api/exclude`, `/api/restore`, `/api/crop` and `/api/brighter`. So a loaded page can show the last ranking without the removed photos from what the app holds: it only has to know that the chosen folder is the ranked one. Marks by hand are saved and already in what a ranking is made from.
- **The page's copies.** The script has a variable for each of these: `folder`, `weights`, `topn`, `peopleCoverage`, `suggestCrops`, `suggestBrighter`, `alike`, `rankedFolder`, and `runFolder` for the step that runs. `renderSettings()` fills the controls from them. `chosenOptions()` sends the six options with every request that needs them. After loading, all have the defaults of the script.
- **The stopgap.** A page that follows a step it didn't start (`joinStep`, after a refusal with 409) keeps its own options. `optionsSent` is false from then on, until the page sends its options for another reason. While it is false, the end of a followed Finish doesn't send the options (`poll`), and an export leaves out N, so that the app exports what it holds. `joinStep` also takes the folder of a running Finish as the ranked one, because it can't ask.
- **Requests.** `poll` asks for the progress of a step, tries twice more after a failure, after 1 and 2 seconds, and then calls `loseStep`. `pollExport` has no handler: one failed request ends the loop, and the page says "Stop export" for ever. `followInstall` tries again every 2 seconds, without an end. `godRun` asks about People Coverage and the suggestions before its first step, and says that it couldn't be started if a request fails. The requests that remove or restore a photo have no handler. No request has a time limit, so an app that accepts a connection and doesn't answer leaves the page waiting.
- **Stop.** `showRunning()` sets `runningStep` before the start is sent, so a Stop in that time is sent at once. `claim()` sets `cancel` back to false. A Stop that arrives before the claim is therefore forgotten, and only the page can close that window: the app can't tell such a Stop from one that was meant for an earlier run.
- **The start waits for models.** `start_step()` answers after the models are loaded. The two folder dialogs answer when the user has chosen. Deleting face data deletes rows and files before it answers.
- **Dates.** `loadDates()` has a loop of its own. It asks the app to read the dates, follows the progress, starts over when another window has asked for another folder, and drops every answer that is older than the last change of the folder field. A failure is silent: the page says all the time that a step can start without the dates.
- **Tests.** `tests/test_answers.py` records the fields of every answer. `tests/test_architecture.py` checks that the script parses, that every address in it is a route and that every id exists. `tests/browser_smoke.py` runs the script in Chromium, in five scenarios; the last lines of its first scenario reload the page and expect Cull.

Constraints: Python 3.9; no new dependency, no build step; the script stays one classic script; the page and `python -m curator run` select the same photos.

## Goals / Non-Goals

**Goals:**
- A loaded page has the app's folder and options, follows a running step, and shows the last ranking.
- The variable `optionsSent` and what depends on it are gone.
- One way to ask the app and one way to poll, with the same answer to a failure everywhere they are used.
- A later change that lets the app hold six more settings adds fields, and changes no structure.

**Non-Goals:**
- Restoring strictness, adaptive thresholds, quality rescue, the similarity threshold, the file type and the pair mode. The requirement "A step runs with the settings that the user set" stays as it is.
- Restoring the selected dates, the last list of Cull, the rows of People, the open step, the filters in Finish or the chips of Cull.
- One renderer for the three galleries (`renderGallery`, `renderRank`, `renderCullStep`).
- Any change to the start lock, to `start_step()` and `_ending()`, or to a step.
- Saving anything: after a restart of the app, the page starts as today.
- A God Mode that goes on after a reload.

## Decisions

### 1. One route that only reads: `GET /api/state`

It answers with exactly these fields:

| Field | Kind | From |
|---|---|---|
| `folder` | null or text | `state['folder']` |
| `running` | null or text | the first step of `STEPS` whose entry has `running` true |
| `running_folder` | null or text | `started_for` of that entry; null if none runs |
| `ranked_folder` | null or text | `ranked_folder()`, or null if the ranking is `replaced` (decision 13) |
| `options.weights` | object with a number for each of the five categories | `state['weights']` |
| `options.topn` | number | `state['topn']` |
| `options.people_coverage` | bool | `state['people_coverage']` |
| `options.suggest_crops` | bool | `state['suggest_crops']` |
| `options.suggest_brighter` | bool | `state['suggest_brighter']` |
| `options.alike` | number | `state['alike']` |

- **The names** in `options` are those that `chosenOptions()` sends and `_take_options()` reads, so the page has one list of names for both directions. `running` is the word of the refusal with 409. Its folder can't be `folder` as there, because that is the chosen one here.
- **One function gives the options**, next to `_take_options()`, which is its counterpart. The route calls it. A later change that lets the app hold the six other settings adds them in that function, and adds a line each in the page's function of decision 2 and in the shape test. Nothing else changes: that is why the options are an object of their own.
- **It changes nothing.** The function reads `state` and calls `ranked_folder()`, which reads two lists. It doesn't call `ranking()` or `build_topn()`, which keep the last selection with People Coverage, and it takes no lock: `_run_lock` is held while face data is deleted, and a page that loads must not wait for that. `running` is read before `started_for`. `claim()` sets both in one step, and `_ending()` leaves `started_for`, so a step that is named has the folder of one of its runs.
- **The guard covers it**, like every route: `_guard_request` is registered for the whole app, and `test_the_guard_checks_every_request` keeps it so.
- **The route is `GET` only.** Another method gets 405 from Flask.
- **Not in the answer: the ranking.** The page gets it as before, from the answers that have it (see decision 3). The removed photos are in those answers too. A copy here would make this answer as large as a progress answer, and give the shape test two places for the same fields.
- **Not in the answer: whether an export or a download runs.** The page already asks `/api/progress/export` when it loads, and `/api/progress/install` when People or Rank is opened. They run next to any step and have their own progress.
- *Why `/api/state`?* It is the name of what it reads. The word "session", which older designs use for this, means a group of photos in `ARCHITECTURE.md`.
- *Why not put the values into the page's markup, as the export profiles are?* Then they would be as old as the page. The page also needs them when it joins a step and when that step ends.

### 2. The page takes the answer into its variables and controls

The page sends no options before it has those of the app. Two variables keep that: `optionsKnown` says whether it has them, and `changedHere` has the names of the options that the user changed on this page and that the app doesn't have yet, with each weight as a name of its own.

One function, `readOptions()`, asks `/api/state` with the polling of decision 7, so up to three times, and takes the answer. Requests for it at the same time share one. `selectAgain()`, a start and God Mode wait for it if the options are not known. Without an answer they send nothing and say what they say today after a failure. An export sends the options first if none were sent yet, so it waits too.

`optionsKnown` is false when the page is loaded, after a refusal with 409 and when a followed step ends. In the last two cases, another window can have changed the options.

`takeState()` takes an answer of `/api/state`:
- It leaves every option alone that is in `changedHere`. `selectAgain()` empties that list when it sends the options, and fills it again if that fails. During a search for improvements the list stays as it is (decision 5). A refusal with 409 empties it, because the page then takes the app's options in place of its own.
- For each other field of `options` that is there, it sets the variable of the page (`weights`, `topn`, `peopleCoverage`, `suggestCrops`, `suggestBrighter`, `alike`). A field that is missing leaves its variable alone, so an answer with more fields, or fewer, does no harm.
- It sets `rankedFolder` to `ranked_folder`.
- It draws the settings of the open step again (`renderSettings()`), which fills the controls from the variables.

It doesn't touch the four variables of Cull and Dedup (`strictness`, `adaptive`, `rescue`, `similarity`), `pairMode` or the chip for the file type. A later change adds them here.

### 3. Loading

The script runs as today up to its end, and then reads the options (decision 2). Until the answer is there or three attempts have failed, Start and God Mode are disabled. The tabs and the controls of the settings work: what is changed there is sent once the answer is there, on top of the app's values.

- **No usable answer:** a message says that Photo Curator doesn't answer, and the page stays as it is today after loading. The next action that sends options reads them first.
- **Otherwise** it takes the answer (decision 2). If `folder` is not null, it sets the page's `folder`, writes it into the folder field, and reads its dates (`loadDates()`), as choosing a folder does. Then:
  - `running` is not null: it joins that step for `running_folder` (decision 4), with this answer. If that is another folder than the chosen one, a message names it. Otherwise there is none.
  - Else, if the chosen folder is the ranked one: it opens Rank (`activateStep('rank')`). That asks for the ranking in the way a change of tab does, by sending the options with `selectAgain()`. They are the ones just read, so the app holds the same afterwards.
  - Else it stays in Cull.
- The request to `/api/progress/export` at the end of the script stays, and uses the polling of decision 7.

*Why Rank, and not the step that was open?* The app doesn't know which step a page shows, and the owner's decision is that a reload shows the last ranking. Rank is the step that made it. Finish shows the same photos one click away. *To undo:* remove the call that opens Rank. The page then opens Cull, and the ranking appears when the user opens Rank or Finish, because `rankedFolder` is set.

*Why send the options to get the ranking, and not `GET /api/progress/rank`?* It is the one way in which the page gets a ranking outside a run, with its checks for an outdated answer and another folder. A second way would need them again. The cost is one `POST` that changes no value. If another window changes an option between the two requests, this page sends the older value: both windows then show what the app holds after their next request.

### 4. Joining a step

`joinStep(step, folder)` is called after a refusal with 409 and when the page loads. After a refusal it first reads the options (decision 2). When the page loads, it has the answer already.

- **No usable answer:** the page doesn't follow. It says that the connection was lost and shows the Start button, as `loseStep` does. The next Start is refused again and leads here again. Showing the ranking again would send the options, so the page reads them first, and sends nothing if that fails too. Following without the app's options would bring back what the stopgap was for.
- **Otherwise** it takes the answer (decision 2), opens the step and shows it as running, as today. The step and its folder are those of the refusal, as today. If the step has ended meanwhile, the first progress answer says so, and the page shows its results.
- The ranked folder comes from the answer. The line that takes the folder of a running Finish as the ranked one goes.
- `runCoverage` stays false for a step that the page didn't start. The app's People Coverage says what is on now, not what Rank was started with, and another window can switch it on while Rank runs. Whether Rank has found the faces follows from its answer, as today.

### 5. When a followed step ends

When a step that the page joined ends, `poll` waits for what this page is sending, reads the options again and takes the answer, because the window that started the step can have changed an option meanwhile. These stay as they are on the page:
- What is in `changedHere`: a change that the page hasn't sent yet, and how alike faces must be, which is only sent with the next request that needs it.
- After Finish, everything that the user changed on this page since it joined, also if it was sent. The window that started the search sends its own options once more at the end, and this page does so too. Taking the app's options could undo what the user switched in this window.

If there is no usable answer, the page keeps what it took when it joined, but doesn't send it: `optionsKnown` is false, so the next action reads the options first.

The answer that said that the step has ended is older than these options. So at the end of a followed Rank, the page sends the options with `selectAgain()`, as at the end of Finish, and shows the photos of that answer.

A step that the page started itself doesn't ask: the page sent the options with the start and with every change since.

**What goes, with `optionsSent`:**
- its declaration, and the three places that set it (`selectAgain`, `startStep`, `joinStep`);
- in `poll`, the condition on the `selectAgain()` at the end of Finish. It is sent in every case again, as before the stopgap;
- in the export request, the condition on `topn`. The request always has the page's N, which is the app's.

### 6. One function that asks

`ask(address, {body, limit, failure})` sends a request and resolves to `{status, d}`. It never rejects.
- Without `body` it is a `GET`. With one it is a `POST` with JSON. A `POST` without content passes `body: null`.
- `status` is the HTTP status, and `d` the answer. A refusal of the app (400, 404, 409) comes through as it is, with its `error`.
- No connection, an answer that is not JSON, or an answer that is not complete within the limit give `status` 0 and `d = {error: failure}`. The caller gives the text, because each place says something else today ("This couldn't be saved. Is Photo Curator still running?").
- No answer comes from the browser's cache (`cache: 'no-store'`). After a step back in the history, Chromium otherwise gave the page the `/api/state` of an earlier load.
- The limit is one constant, 10 seconds, and ends the request with an `AbortController` and a timer. It covers reading the answer. `limit: null` switches it off.

**With the limit:** `/api/weights`, `/api/exclude`, `/api/restore`, `/api/toggle-status`, `/api/crop`, `/api/brighter`, `/api/people/ignore`, the start of an export, `/api/state`, and what God Mode asks before its first step (`/api/progress/install`, `/api/people/problem`, `/api/crops/problems`, `/api/brighter/problems`). The requests that remove or restore a photo get a message for a failure, which they lack today.

**Without a limit:** the start of a step (`/api/run/…`), because it waits for a model, and the two folder dialogs (`/api/browse`, `/api/browse-output`), because the user decides when they answer.

**Left as they are,** with the handlers they have: the start and the stop of the download, the requests to stop a step or an export, and deleting face data, which gets no limit because it deletes files. Also the requests that only read for one view and fail without harm: the shortcuts, the details of a photo, the used dates and the rows of People.

### 7. One function that polls

`keepAsking(once, each, lost)` calls `once()`, which returns what `ask` returns.
- With an answer, it calls `each(d)`. If that returns true, it asks again after 300 ms, and the count of failures is 0 again.
- Without a usable answer, it tries again after 1 second, then after 2 seconds, and after the third failure in a row it calls `lost()`. These are the numbers of `poll` today.
- A slow answer is a failure (decision 6). So an app that is gone is noticed after about 3 seconds, and one that accepts connections and doesn't answer after about 33.

Reading the options uses it too (decision 2). The other three places:

| Loop | `each` | `lost` |
|---|---|---|
| A step (`poll`) | what `poll` does with an answer today | `loseStep`, as today |
| The export (`pollExport`) | the bar and the status; at the end the result | says that the connection was lost, shows the export button again, and shows no result |
| The download (`followInstall`) | `showInstall`, with both answers that `checkInstall` asks for, as one `once()` | says in its box that the connection was lost, with "Try again", and stops. That button joins a download that still runs, and opening People or Rank asks again, as today |

An export that the app refuses with 409, because one runs, is followed (`followExport()`), as a step is. So a page that lost an export that still runs finds it again with the next press on Export. Today that press only shows the refusal.

### 8. The polling for dates stays as it is

The package of work behind this change left open whether `loadDates()` should use the polling function. It doesn't.

- Its loop does more than ask and retry: it starts the reading over when another window has taken it, and drops answers by a counter that changes with every key in the folder field. The polling function would need both as options that nothing else uses.
- A failure there needs no message and gives nothing back: no button is stuck, and the page says that a step can start without the dates.
- Known and accepted: if a request of that loop fails, the line "Reading when the photos were taken…" stays until the folder is chosen again.

*To undo:* give `keepAsking` a way to end from `each` with a new start (for the other window), call it from `follow` in `loadDates()` with the counter check at the top of `each`, and let `lost` empty `datesProgress` and draw the box again.

### 9. A Stop before the start is answered

`startStep` remembers that a start is on its way. `doStop` in that time sends nothing: it shows "Stopping…", disables the button and remembers that a Stop is wanted.
- **The start is accepted:** the page sends the Stop, and follows the step, which ends as `stopped`.
- **The start gets no answer:** the app can have taken it all the same. The page asks what the app holds (decision 7). If this step now runs for the folder that it was started for, the page sends the Stop and follows the step, as if the start had been answered. Otherwise nothing is sent, and the page says that the step couldn't be started. Without a wish to stop, a start without an answer is as before: the next press on Start leads to the step if it runs.
- **The start is refused for another reason:** nothing is sent. `refuseStep` shows the Start button, and the wish is forgotten.
- **The start is refused because a step runs:** nothing is sent, and the page joins the running step. The Stop was for the step that the user started, not for one of another window. Today, a Stop in that moment stops the other window's step if it is the same one.

God Mode's button calls `doStop` too, so it gets the same. A Stop during the loading of a model now arrives when the model is loaded, and no longer during it. The step ends as `stopped` in both cases, because it looks at the request before its first photo.

*Why not send it at once and again after the answer?* The first of the two is the request that can stop a step of another window.

### 10. Dead code

Each was checked with a search for its name in `web/`, `tests/`, `packaging/`, `docs/` and the files in the root, and by reading every place that was found:

| What | Why it is unused |
|---|---|
| `toggleStatus()` | The search finds only its definition. The gallery and the large view call `cullSetTier` and a copy of it. |
| The Cull branches of `cullCard()` | Its one caller is `renderGallery()`. That is called from `poll` in the branch that is left for Dedup, after People, Rank, Finish and Cull have theirs, and from the two buttons of the pager, which `updatePager()` only shows in Dedup. Tabs are blocked while a step runs, so `currentStep` is `dedup` there. The branches for another step, with the `.status-toggle` button and the score, never run. The function is renamed `dedupCard`. Its markup for Dedup stays the same, character for character. |
| `.status-toggle` in `page.css` (two rules) and in the selector of the gallery's click handler | Only the dead branch makes such an element. `.badge-tier` stays. |
| `renderedCount` | Written in four places, read in none. |
| `photoIdx` | Read only in `cullCard`, for `data-i`, which `renderGallery` overwrites in both of its branches right after. |

### 11. One function changes a tier

`cullSetTier(path, tier)` and the handler of the button in the large view send the same request and update the same numbers and the same photo. One function does it and returns a promise that says whether it was saved. The large view then also updates the photo it shows and draws itself again. It uses `ask`, so a failure gets a message, which it lacks today.

### 12. `autocomplete="off"`

A browser can put earlier values into controls after a reload or a step back in the history, without an event, so that a control shows a value that its variable doesn't have (keep-settings-across-tabs-and-god-mode, decision 5). Four controls have the attribute. These get it too, because the script fills each from a variable:
- in Rank: the five sliders of the weights (`w_…`), `topn`, `peopleCoverage`;
- in Finish: `suggestCrops`, `suggestBrighter`;
- in People: `alike`;
- in Dedup: `pairMode`;
- in Cull: the two sliders and the two fields of the dates (`dateFrom`, `dateTo`, `startTime`, `endTime`);
- the folder field (`folderInput`) in `page.html`, which the script now fills when the page loads.

Not the two controls of the export (`exportProfile`, `exportOutput`): the script fills them from what the browser remembered, and reads them when Export is pressed, so what they show is what is used. Whether a browser restores each of the new ones was not tried. The attribute costs nothing where it doesn't.

### 13. A ranking from before the last Cull or Dedup

The window that starts Cull or Dedup stops showing the ranking (`showRunning()` empties `rankedFolder`), because it is from before. The app keeps it. So the entry of Rank gets one more field, `replaced`: `empty()` sets it when it empties the entry of Cull or Dedup for the folder that the ranking is from, and a new Rank begins with a new entry, where it is false. `/api/state` then answers with null as the ranked folder. A loaded page, or one that followed the step, shows what the window that started it shows.

- Only this answer uses the field. The ranking itself, its other answers, the start of a search and the export are as before, also for a window that was open all the time and still shows the ranking.
- A start that is refused doesn't empty anything, so it doesn't set the field.
- *Why not `cull_changed`?* It is about marks by hand, after which the TOP N stays with a note. Setting it here too would change what the other answers say.
- *To undo:* remove the field. A reload then shows the ranking from before.

### Earlier decisions that this replaces

- **one-way-to-start-and-end-a-step, decision 7** ("The page") says that a page that follows a step doesn't send its own options and keeps them, with `optionsSent`, and that it takes the folder of a running Finish as the ranked one. The page now takes the app's options and the ranked folder from `/api/state`. Under its risks, that design accepts "A page that joins a step has its own options" and "Following needs a press on Start". Both are gone.
- **keep-settings-across-tabs-and-god-mode, decision 5** ("The browser doesn't restore these controls") names four controls. It holds, and now covers every control that is filled from a variable.
- **close-small-safety-and-error-gaps, decision 6** ("The page's script: one way back after a failure") gave `poll` its three attempts. They move into the polling function, with a time limit, and the export and the download get them too.

The index of decisions in `ARCHITECTURE.md` gets a line for this change under "Steps of the page" that names the first of these. "The files of the page" there gets a short paragraph: the script takes the folder, the options and the ranked folder from `/api/state` when it loads, when it joins a step and when that step ends, and it asks the app through two functions, one that never fails and one that polls.

### What it means for the two front ends

- **The page:** everything above.
- **The command line:** nothing. `curator/` is not touched. `run` takes its settings from its options, has no `state`, and a run next to the app changes nothing that `/api/state` answers.
- **The selection:** unchanged for the same folder and settings. `tests/test_recorded_results.py` and `tests/test_cli.py::test_the_same_photos_as_god_mode` pass without a change.

### Documents

- `ARCHITECTURE.md`: as above.
- `README.md`: two or three sentences under "Run": a reload, or a second window, shows the folder, the options of Rank and Finish and the last ranking again, and follows a step that runs; the settings of Cull and Dedup and the selected dates start anew; nothing of this outlasts the app.
- `AGENTS.md`: the sentence about what the browser test covers gets the reload and the dropped answer. No new line.
- `SECURITY.md`: no change. Nothing new is stored, and the new answer has nothing that the page doesn't get from other answers, behind the same guard.

## Risks / Trade-offs

- [Two windows change the same options] → The last request wins, as today. A window shows the app's values again after its next request that answers with the ranking, after a reload, and when a step it follows ends. No window is told when another one changes something.
- [A request that ran into the time limit can still have been done] → The page says that it couldn't be saved, and the app has saved it. All these requests answer with the whole ranking or the whole state of a photo, so the next answer shows what the app has.
- [10 seconds can be short for a large answer over a slow remote connection] → The limit is one constant. A progress answer of Cull for thousands of photos is the largest one. Three slow answers in a row are needed before the page gives up, and a press on Start then leads back to the step.
- [A Stop during the loading of a model is sent later than today] → The step ends as `stopped` either way. The button says "Stopping…" meanwhile.
- [A Stop after a lost answer can't tell whose step runs] → If another window has started the same step for the same folder in that moment, the Stop ends that one. The app doesn't say who started a step.
- [A start that never answers, and doesn't fail either, keeps the button on "Stopping…"] → It has no time limit, because it can wait for a model. A reload shows what the app does.
- [After a reload during God Mode, the steps that were left don't run] → As today. The scenario in `finish-step` now says so.
- [After a reload, the selected dates are all dates] → As today for a reloaded page. The steps after Cull use the dates of the last Cull, and the page says when those differ from the selected ones.
- [A folder that was only typed is not restored] → The app learns the folder from Browse and from a start. Sending every typed path to be remembered would let a half-typed path become the chosen folder.
- [The loading code disables Start for a moment] → The answer is local and small. If the app is gone, the buttons work after about 3 seconds, and if it accepts connections and doesn't answer, after about 33.
- [Parts of this have no automatic test] → The browser test covers a reload during a step and after Rank, a dropped answer, a change before the page has the options, and a Stop before the answer. In the middle of a step it also covers a second window with other options: that it takes those of the app when it follows and when the step ends, and that a Stop that it wanted for its refused start isn't sent. The loss of an export or a download, the time limit, `autocomplete` and the browser's cache are checked by hand, and the tasks say how. The browser test can't see the cache, because looking at each request switches it off.

## Migration Plan

No data changes. The change is deployed with the app. To go back, revert the commits: the route is only used by the page of the same version.

## Open Questions

- Should a reload also bring back the selected dates, and the last lists of Cull and People? The app holds what is needed for the lists, but not the selection of the dates. Neither is needed for this change, and each would be more fields in the same answer.
