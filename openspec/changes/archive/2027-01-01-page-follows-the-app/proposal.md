# Proposal

## Why

The app remembers the chosen folder, the options of the selection and the last ranking while it runs, but the page can't read them. A page that is loaded again starts with its own defaults: the folder is gone, TOP N is 50 again, a running step is only found by pressing Start, and the last ranking only comes back by choosing the folder again. Since a second start is refused, the page follows a step that it didn't start, but with a stopgap: it keeps its own options and remembers in a variable (`optionsSent`) that the app has others. The requests of the page also differ in what they do when the app doesn't answer: the progress of a step is asked for three times, the export's loop has no handler at all, the loop of the download tries for ever, and no request has a time limit. And the script carries code that nothing uses.

## What Changes

Each item says whether a user can see a difference. *Command line:* none of this applies to `python -m curator run`. It has no page, takes its settings only from its options, and sends no requests to the app.

**The app says what it holds**

1. **One new route that only reads: `GET /api/state`.** It answers with the chosen folder, the step that runs and the folder it was started for, the folder of the last ranking, and the options that the app holds today: the weights, TOP N, People Coverage, the two switches for suggestions and how alike faces must be. It changes nothing. The guard of all routes covers it. Not visible by itself.

**The page uses it**

2. **A loaded page shows what the app holds.** Visible. After a reload, the folder is chosen again and the controls show the app's options. If a step runs, the page opens it with its progress and a working Stop button, without a press on Start. If nothing runs and the chosen folder is ranked, the page opens Rank with the same TOP N, and the photos that the user removed are still removed. Otherwise it opens Cull, as today.
3. **A page that follows a step takes the app's options.** Visible in a second window and after a reload: the controls show the options that the step runs with, also when another window changes them meanwhile. The page sends no options before it has those of the app, so a change that is made while the page loads, or after the app didn't answer, doesn't replace them with defaults. The stopgap goes: the variable `optionsSent` and the special cases that depend on it in `joinStep`, `poll` and the export request.
4. **Not restored by this change:** strictness, adaptive thresholds, quality rescue, the similarity threshold, the file type and the pair mode. The app doesn't hold them yet, so a reload still brings back their defaults, as the requirement "A step runs with the settings that the user set" says. That requirement is not changed. The answer is built so that a later change only has to add these fields. Also not restored: the selected dates, and the last lists of Cull and People.

**Requests that fail**

5. **Two small functions replace the ways of asking that differ today.** One asks the app and never fails: no connection, an answer that is not JSON, or an answer that takes longer than about 10 seconds become an error value. One polls: after a failure it tries again after 1 and after 2 seconds, and after the third failure in a row it stops and says that the connection was lost. The steps, the export and the download for People use it. Visible: an export or a download that the page can no longer follow now says so, where the page stayed on "Stop export" for ever or tried for ever without a word. One dropped answer changes nothing, as today.
6. **No time limit where the user or a model decides how long it takes:** the start of a step, which can wait for a model, the two folder dialogs, and deleting face data.
7. **An export that is refused because one runs is followed**, as a step is. Visible only after the page lost an export that still runs.
8. **A Stop that is pressed before the app has answered the start is sent once the start is accepted.** Today it is sent at once. If it arrives before the app has taken the start, the app forgets it, and the step runs. Visible only as the absence of the defect. If the start is refused, nothing is stopped: also not a step of another window.

**Tidying up**

9. **Dead code is deleted:** `toggleStatus`, the branches of `cullCard` that only Cull would reach (the function is only used for Dedup and becomes `dedupCard`), the styles of `.status-toggle`, and the variables `renderedCount` and `photoIdx`. Not visible.
10. **One function changes a tier**, for the grid and the large view, which have a copy each today. Not visible.
11. **`autocomplete="off"` on every control that the script fills from a variable**, and on the folder field, so that a browser can't put an older value into it without the script noticing. Four controls have it already.

Not changed: the three functions that draw a gallery; the lock of a start, the steps and their results; every path, method and field of the existing answers; how the dates of a folder are polled (the design says why).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `step-control`:
  - "The page follows the running step" is modified: the page takes the app's options, also when the step ends.
  - "A start or a connection that fails" is modified: it says how many attempts, and that a slow answer counts as a failure.
  - New requirements: what the app says it holds; that Cull or Dedup replaces the ranking; what a loaded page shows; that the page sends no options before it has those of the app; the time limit of the page's requests; an export or a download that can no longer be followed; a Stop before the start is answered.
- `finish-step`: in "God Mode ends in Finish", the scenario about a reloaded page no longer fits, because a reloaded page follows the running step by itself. It is reworded, and a scenario says what a reload during God Mode does.

`local-access` needs no delta: its requirements are about every request, so they cover the new route. "A step runs with the settings that the user set" stays word for word.

## Impact

- **Code, the page's Python** (`photo_curator.py`): one new route, which only reads `state`.
- **Code, the page's script** (`web/static/page.js`): the loading code at the end, `joinStep`, `refuseStep`, `startStep`, `doStop`, `poll`, `loseStep`, `follow`, `godRun`, `selectAgain`, the export's request and `pollExport`, `checkInstall` and `followInstall`, the requests that save something, and the deleted code.
- **Markup and styles**: `autocomplete="off"` in `web/templates/page.html` (the folder field) and in the markup that the script makes; two rules less in `web/static/page.css`.
- **API**: one new path, `GET /api/state`. No other path, method or field changes.
- **Stored data**: none. The route reads what the app has in memory, and nothing is saved.
- **Dependencies**: none added.
- **Documents**: `ARCHITECTURE.md` (the index of decisions, and the two functions), `README.md` (what a reload does).
- **Tests**: a new file for the route, a line block in the shape test `tests/test_answers.py`, the guard test, and the browser test `tests/browser_smoke.py`, which gains a reload during a step, a reload after Rank and a dropped progress answer within its five scenarios.
