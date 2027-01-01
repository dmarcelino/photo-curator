# Design

## Context

See `proposal.md` for the reasons. This is how the code is today, by name. Where it says "run", the behaviour was seen in a run of the tests' client with generated photos; the rest is from reading.

- **The entry of a step.** `_blank()` gives every entry `range` (`ALL_DATES` at first) and `src_folder`. `_new_dedup()` adds `outdated`, `_new_rank()` adds `replaced` and `cull_changed`. No entry knows the settings it was made with. `state['settings']` is the one `Settings` that the app holds, replaced as a whole by `_put_options()`.
- **A start.** `start_step()` claims the step with `claim()`, which calls `_asked()` under `_run_lock`. `_asked()` checks the dates, puts the settings of the request in place with `_put_options()`, and returns the function of the step with the folder and the settings already given (`partial(work, folder, settings)`), the models it needs and the selected dates. After the models are loaded, `empty(step, folder, selected)` puts a new entry in place, with `range` from `_range_for()`. The `run_…` function then makes its `Analysis` with `replace(settings, **s['range'])`.
- **Which dates.** `range_from(step, folder)` names the earlier step whose dates apply: a complete Cull, or for Rank a Dedup that `_usable_dedup(folder)` accepts. `_range_for()` copies that step's `range`, or takes the selected one. `api_ranges` answers the same for the page, and `_asked()` uses `range_from()` to decide whether bad dates in a request matter.
- **Whether Rank builds on Dedup.** `_usable_dedup(folder)` is true if Dedup is complete for the folder, kept something and is not `outdated`. `_outdate_dedup(folder)` sets `outdated` when Cull starts for the folder and when a mark changes whether a photo is kept. `run_rank` then takes Dedup's `kept_paths`, or else what Cull kept, or else all photos, and applies `decide.without_other_types()` to them. If there is a complete Dedup that is outdated, it adds "Cull changed, run Dedup again to leave out duplicates" to its status.
- **The two cases with a RAW and a JPG of one shot** (run). Cull and Dedup for all types: Dedup says "1 unique of 2" and keeps the JPG. Rank with `type: raw` then filters the one JPG away and says "No RAW images to rank". Rank with `pairs: raw` finds no pair in the one JPG and ranks it ("ranked 1 dedup survivors"). `python -m curator run --type raw` and `--pairs raw` both select the RAW file with exit code 0, because `pipeline.run()` applies `decide.without_other_types()` to what Cull kept and only then looks for similar photos.
- **Dedup's count** (run). In a folder with three photos and a damaged `broken.jpg`, without a Cull: "Done in 0s · 4 unique of 4 (100%) · 0 dupes · couldn't read 1 file: broken.jpg". `Analysis._group()` gives a photo without values a group of its own ("never a duplicate"), so it is in `analysis.best()`, in `kept_paths`, on a card, and in `stats.groups`. The Rank after it says "ranked 3 dedup survivors … couldn't read 1 file: broken.jpg". Cull counts its tiers only from the photos that have values.
- **A step that something else ends.** `_ending()` catches `Stopped` and `Exception`. For anything else, such as `SystemExit`, its `finally` sets `outcome` to `failed` and `running` to false, and the status stays the last progress text. `tests/test_start_and_end.py::test_a_step_that_ends_with_more_than_an_error` checks `outcome` and `running`, not the status.
- **Folders.** The app compares folders as text: `_is_complete()` (`s['src_folder'] == str(folder)`), `empty()` for `replaced`, `_outdate_dedup()`, `finish_problem()`, `api_ranges` and `api_toggle_status`. The saved data has its own key, `os.path.realpath()` of the folder (`_folder_key` in `curator/store.py`). Run: after a Cull of `…/photos`, a Rank for `…/photos/`, for a link to it and (on a system that ignores case) for `…/PHOTOS` each ranks "all photos", and a Cull for `…/photos/` after a Rank of `…/photos` leaves `replaced` false. On that system, `os.path.realpath('…/PHOTOS')` keeps the capitals, and `os.path.samefile()` says that it is the same folder; both seen with Python 3.9 and 3.12.
- **The page.** Its script compares `folder` with `running_folder`, `ranked_folder`, the `folder` of a ranking and of a 409, and its own `culledFolder` and `peopleFolder`, all as text. It gets a folder from the dialog, the recent folders or the text field.
- **Tests.** Three cases are expected to fail, strictly, in `tests/test_earlier_results.py`: `test_rank_with_another_setting_than_dedup` (two) and `test_another_spelling_of_the_folder`. They are the last `xfail` in `tests/`. `tests/test_people_coverage_page.py::test_the_pair_setting_was_changed_after_dedup` expects that Rank keeps the RAW half that a Dedup with "keep RAW" kept, although Rank asks for "keep JPG".

## Goals / Non-Goals

**Goals:**

- A result says which settings it was made with, in one field, so that "does this result still fit" is one comparison and not a field per question.
- The two cases give what the command line selects, with a note to run Dedup again.
- Nothing changes for a user who runs the steps with the same settings and one spelling of the folder: same photos, same statuses, same answers.

**Non-Goals:**

- No step other than Rank gets a new reason to leave a result aside, and no setting other than the file type and the RAW+JPG setting is such a reason.
- Dedup still hands a photo that it couldn't read to Rank, shows its card and counts its group in `stats.groups`. Only the sentence of the final status changes.
- The saved data keeps its key for a folder. Nothing in `curator/store.py` changes.
- The page's script only shows the note of decision 7. What a typed folder in another spelling looks like on the page is not part of this.
- Nothing in `decide.py`, `dedup.py`, `ranking.py`, `measure.py` or `curator/cli.py`, and no version.

## Decisions

### 1. An entry records the settings, and the range is read from them

`_blank()` gets `settings` (`None` until the step was started) in place of `range`. The recorded value is the `Settings` that the step's `Analysis` gets: the settings that the app held at the start, with the dates that the step uses in `start` and `end`. `Settings` has had those two fields since the range of dates was built, and the `run_…` functions already put the range there.

- `empty(step, folder, settings, selected=None)` decides the dates as today, with `_range_for()`, records `replace(settings, **those)` in the new entry, and returns that value. For Finish it records the settings as they are: its photos are those of the ranking, and it takes no range, as today.
- `_asked()` returns the settings next to what it returns today, and gives the `run_…` function only the folder (for Finish the ranking and the names). `start_step()` passes what `empty()` returned as the next argument, before the loaded models. For People, whose function takes the entry between the settings and the model, `_asked()` returns a small function that puts them in that order. So the signatures of the `run_…` functions stay: `run_cull(folder, settings)`, `run_dedup(folder, settings)`, `run_rank(folder, settings, model=None)`, `run_finish(ranking, names, settings, finder, body_model=None)`, `run_people(folder, settings, entry, model)`. What changes is that the value has the dates in it, and each function makes its `Analysis` with it as it is. The five `replace(settings, **s['range'])` go.
- One small function gives the range of an entry as the answers have it: `{'start': …, 'end': …}` from the recorded settings, and both `None` when there are none. `ranking()`, `api_progress`, `api_ranges` and `_range_for()` read it. `run_rank`, which hands its faces to People, hands over its recorded settings where it handed over its range.
- The dates are decided in `empty()`, after the models are loaded, where they are decided today, and not earlier under the lock: a mark can make Dedup outdated while a model loads, and the step should start with what holds then.

Every answer keeps `range` with the same values, so `tests/test_answers.py` and `tests/test_date_range_page.py` pass unchanged. That is what shows that this step moves and changes nothing.

*Alternative:* keep `range` and add `settings` without the dates. Rejected: two fields would say which dates a step used, and the comparison in decision 2 would have to know that the dates are elsewhere.

*Alternative:* let the `run_…` functions read the settings from their entry and take no argument for them. Rejected: the tests call them through `run_here()` with a `Settings`, and a function that gets what it works with is easier to read than one that fetches it.

### 2. A table says which results a setting makes outdated

In `curator/pipeline.py`, next to `SETTINGS`: a table with one line for every field of `Settings`, which names the steps whose results a later step can't build on if that field has another value than the results were made with. And one function that takes a step and two `Settings`, the recorded one and the one that is asked for, and returns the names of the fields that differ and that count for that step, in the order of `Settings`. It opens nothing.

| Fields | Makes outdated | Why |
|---|---|---|
| `type`, `pairs` | Dedup | Dedup groups only the photos of the file type and keeps one half of each pair. A Rank with another value would filter what is left once more, and lose photos or keep the wrong half. |
| `strictness`, `adaptive`, `rescue` | nothing | They make Cull's tiers, and the later steps take Cull's list as it is. That is so today, and stays. |
| `similarity` | nothing | Rank doesn't group. It takes the groups that Dedup made. |
| `weights`, `top`, `people_coverage`, `alike`, `suggest_crops`, `suggest_brighter`, `profile` | nothing | They are used after the photos are scored: in the selection, the search for improvements and the export. |
| `start`, `end` | nothing | A later step can't have other dates than the result it builds on: it takes them from there (`range_from()`). |

It is in `curator/` because it is a rule that decides from values, and the page's Python only asks it. The command line doesn't use it: `run()` has no earlier result. The table has every step's name as a possible value, though only Dedup occurs, so that a later setting has a place without a new mechanism.

*Alternative:* compare the two fields directly in `_usable_dedup()`. Rejected: the next setting that Dedup depends on would be forgotten there, and no test could notice.

*Alternative:* let another strictness make Cull outdated for Dedup and Rank. Not done: it is not in the owner's decision, and every step's request carries all settings since the first half of this work, so a Rank started from a window with an older strictness would throw Cull's list away.

### 3. `_usable_dedup` gets the settings that are asked for

`_usable_dedup(folder, settings)` is true if Dedup is complete for the folder, kept something, is not `outdated`, and the function of decision 2 finds no difference between Dedup's recorded settings and `settings`. `range_from(step, folder, settings)` and `_range_for()` pass them on. Who calls, with which settings:

- `run_rank`: its own, through the function that also gives the note (below).
- `empty()`, through `_range_for()`: the settings that the step will run with.
- `_asked()`, to decide whether bad dates matter: the settings that the request would give. So it calls `_take_options(data)` first, which changes nothing, then checks the dates, then calls `_put_options(data)`. A start that is refused for its dates still leaves the settings as they were.
- `api_ranges`: the settings that the app holds now. The page sends a change of the file type or the pair setting at once, so that is what the next start will have. The app still decides which step's dates apply.

In `run_rank`, the three branches stay: Dedup's photos, or what Cull kept, or all photos. The note in the status is chosen in this order:

1. There is a complete Dedup with photos for the folder, and it is `outdated`: "Cull changed, run Dedup again to leave out duplicates", word for word as today, also if a setting differs too.
2. Otherwise, a setting differs: "The file type changed since Dedup, run Dedup again to leave out duplicates", "RAW+JPG pairs changed since Dedup, …", or "The file type and RAW+JPG pairs changed since Dedup, …". The words are the `label` of the lines of `SETTINGS`, so a field that is classified later has its words already.
3. Otherwise none.

One function, `_changed_since_dedup(folder, settings)`, gives the first part of that note, `''` if Dedup can be built on, and `None` if there is no complete Dedup with photos for the folder. `_usable_dedup()` asks it, and `run_rank` asks it once, for the photos and for the note, so that the two always agree.

The note is a part of the sentence that says what was ranked. A Rank that has nothing to rank says "No RAW images to rank" without it, as it does today without "Cull changed". Where else the note is shown is decision 7.

One note is enough, because one Dedup cures both. `decide.left_out()` keeps its rule that the half of a pair that was ranked stays "whatever the setting, which can be newer than the last Dedup". On the page that can no longer happen after this change; the function is the core's and is not touched.

What `python -m curator run` does in the two cases: it selects the RAW file. After this change the page ranks the RAW file too, with the note. The two are the same in this folder, and not in every folder: the page then ranks what Cull kept without grouping it, where the command line groups. That difference is what the note is about, and it is the owner's decision to use Cull's photos and say so, as after a changed mark.

### 4. Dedup's final status counts what it could measure

In `run_dedup`, the last status is made from two numbers that leave out the photos of its list that are in `analysis.problems`: the total is the photos of the list without those, and the unique ones are `kept` without those. The dupes are the difference, and the percentage is of the new total, or 0 if the total is 0. A photo without values is always alone in its group, so leaving it out of both numbers leaves the dupes as they were. The one exception is a photo that could be measured for its group, but not when Dedup looked at it more closely to tell it from a similar one: it is in `analysis.problems` and can be in a group with others. It is left out as well, because the status names it. `_unread()` and `_changed()` name the photos after the numbers, as today.

All of `analysis.problems` is left out, also a photo that changed while it was measured: Cull's count has neither, and the status names both kinds. With no problem, the sentence is the same as today, character for character.

The status of a Dedup that was stopped ("Stopped · 3 unique of 5 …") and the text while it runs are not changed: the owner's decision is about the final status, and a stopped Dedup names no unread photos at all.

*Alternative:* don't give an unread photo a group. Rejected: Rank gets that photo from Dedup today, tries it again and names it. Changing that changes which photos a step works on, which this change must not.

### 5. `_ending` sets the status for everything that is no `Exception`

One more branch in `_ending()`, after the one for `Exception`: it logs in the same way, sets the status to `Error: `, the class name of what ended the step, and its text if it has one (`Error: KeyboardInterrupt`, `Error: SystemExit: 1`), and raises it again. The text alone would say nothing for an exit code. The `finally` sets `outcome` and `running` as today. The thread still ends with what was raised, as the existing test expects.

### 6. One function says whether two names are the same folder

`curator/folders.py` gets `same_folder(a, b)`. It is true if the two names are equal as text; or if `os.path.realpath()` of both is equal, which is the store's key and covers a separator at the end, `..` and links; or if `os.path.samefile()` says so, which covers another case where the system ignores it. It is false if one of them is empty or `None`, and if `samefile` can't look (`OSError`), for example because one of the folders is gone, or if no folder can have such a name (`ValueError`): a name can have a character that none has.

**A result remembers the folder itself.** `same_folder()` looks where a name points to now, and a link can point to another folder than when the step started. With only the name, a Rank for the second folder used the Cull of the first one for the photos with the same names. So `empty()` also records `place` in the entry, the `realpath()` of the folder at the start, and a folder that is asked for is compared with that. Each step has its own, because each can have started at another time.

Every comparison of a folder with a result in `photo_curator.py` uses it that way: `_is_complete()`, the line for `replaced` in `empty()`, `_outdate_dedup()`, `finish_problem()`, those for `api_ranges`, and the one in `api_toggle_status` (whose local variable gets another name). `finish_problem()` and `api_ranges` ask `_is_ranked()`. Only `replaced` also counts an equal name: after a Cull for a link that points to another folder since, the page would otherwise show the old ranking as the one of that Cull, because it compares names.

**The request for the ranges looks nothing up.** `GET /api/ranges` gets a folder that nobody checked, and another page in the browser can send it: a GET has no `Origin`, so the guard lets it pass. On Windows, looking up a name such as `//server/share` makes the system contact that computer, which the app must never do. So `empty()` also remembers in `state['places']` where each name pointed when a step was last started for it, and the route takes the folder from there with `_known_place()`. The names are compared after `os.path.normcase(os.path.normpath(…))`, which only changes text. What the route then compares are the recorded folders of the steps. A name that no step was started for has no ranges: for a link, or another case of the name, the page shows the selected dates until then. The start itself does look, and decides which dates are used. The other routes that got a comparison in this change are those that start a step, which looked the folder up before this change too, and the one for a mark, which compares recorded folders.

Nothing is rewritten: `state['folder']`, `started_for` and `src_folder` keep the text of the request, and so do `running_folder`, `ranked_folder`, the `folder` of a ranking and of a 409, and the path of every photo. The script's comparisons of text go on working.

Not changed: the entry of the dates, which the page asks for by name and compares as text; and the recent folders, which can list two spellings as today.

*Why not a normal form that is made once, where the request enters?* That was the first idea: take `realpath()` in `api_run` and keep it next to the page's spelling. It fails for another case of the name: on a system that ignores case, `realpath()` returns the name as it was typed (seen on macOS with Python 3.9 and 3.12), so two keys would differ for one folder. Telling the true case needs code per system. `samefile()` compares what the system says the folder is, on all three systems. The price is that the comparison looks at the disk when the texts differ. When they are equal, which is so for the same folder under its own name, nothing is looked at.

*Alternative:* pass `realpath()` of the folder to the steps. Rejected: the photos' paths in the answers, and the folder that the page shows and compares, would change for a link.

### 7. Rank and Finish show why there is no Dedup

The note of decision 3 is in Rank's status, and that is not enough. God Mode sends the settings of the page with every step, and the user can change the file type or the RAW+JPG setting while it runs, so a Rank in God Mode can leave the Dedup before it aside. God Mode then goes on to Finish, where the status of Rank isn't shown, and a page that is loaded again doesn't show it either.

The note about a mark that was changed after Rank has neither problem: it comes from a field of the ranking, `cull_changed`, and the page shows it above the photos in Rank and Finish. The new note goes the same way. Rank's entry gets `without_dedup`, the first part of the note (`_changed_since_dedup()`), or an empty text if Rank built on Dedup, if there was none, or if nothing could be ranked. `ranking()` has it, so all answers with a ranking have it. The page adds one sentence to the same line: "RAW+JPG pairs changed since Dedup, so this TOP N can have duplicates. Run Dedup and then Rank again to leave them out."

It has every reason of decision 3, also "Cull changed", which was only in the status too. So the cases behave the same, and no code has to tell them apart. The message "God mode complete" stays as it is, as with a changed mark.

*Alternative:* disable the settings while God Mode runs. Not done: that is another change of what the user can do.

### The order of the commits

Moving, changing and adding are separate commits. Each test for new behaviour is written first and seen to fail.

1. **Moving:** decision 1. No answer changes. Shown by `tests/test_answers.py`, `tests/test_date_range_page.py`, `tests/test_start_and_end.py` and `tests/test_recorded_results.py` passing with no edit, and by the three expected failures still failing.
2. **Adding:** the table and the function of decision 2, with their tests. Nothing calls them yet.
3. **Changing:** decision 3. Two expected failures become passing tests; `test_the_pair_setting_was_changed_after_dedup` is corrected; one test per field; one for the dates.
4. **Changing:** decision 4, with its test.
5. **Changing:** decision 5, with its test.
6. **Adding:** `same_folder()` with its tests. Nothing calls it yet.
7. **Changing:** the comparisons of decision 6. The last expected failure becomes a passing test; tests for a link, another case, `replaced`, a mark, and the spelling in the answers.
8. **Documents.**
9. **After a review:** the status of decision 5, the recorded folder and the ranges of decision 6, and decision 7, each in a commit with its tests, and before them a test that was missing for decision 1.

### Earlier decisions that this replaces

- **"Each step remembers its range in `state`"**, decision 7 of `cull-date-range` (archived as `2026-12-30-cull-date-range`): each step remembers its settings, which have the range. Its picture "Rank on a valid Dedup? → range of that Dedup" still holds, and a valid Dedup now also has Rank's file type and RAW+JPG setting.
- **"All five have `running`, `cancel`, `outcome`, `started_for`, `progress`, `status`, `photos`, `range` and `src_folder`"**, decision 2 of `one-way-to-start-and-end-a-step` (`2026-12-31-…`): `settings` takes the place of `range`.
- **"another `Exception` → … `status = "Error: …"`"** as the only case with that status, decision 4 of `one-way-to-start-and-end-a-step`: whatever ends a step, except a Stop, gives it.
- **"Each function makes its `Analysis` with that value and the range of its entry: `replace(settings, **s['range'])`"**, decision 7 of `one-definition-of-a-setting` (`2027-01-01-…`): the value that a function gets has the dates already. Its table of signatures still holds.
- **"Dedup and Rank ask for the unread photos at the end"**, decision 3 of `close-small-safety-and-error-gaps` (`2026-12-31-…`), still holds; this adds that Dedup's numbers leave them out.

`ARCHITECTURE.md` gets these in its index of decisions (task 8.2).

### What it means for the two front ends

The page: Rank's result in the cases of decision 3, two status texts, and folders in another spelling. `python -m curator run`: nothing. Its options, help, messages and their order, exit codes and JSON result are untouched, and `curator/cli.py` is not edited. Both give the same selection for a folder and settings as before; `tests/test_recorded_results.py` and `tests/test_cli.py::test_the_same_photos_as_god_mode` pass unchanged. God Mode meets decision 3 only if the user changes the file type or the RAW+JPG setting, or a mark, while it runs; decision 7 is about that.

### Documents

- `README.md`: where it says that the file type and the RAW+JPG setting carry into Rank, one sentence: after a change of either, Rank uses what Cull kept, or all photos without a Cull, and Rank and Finish ask for Dedup again.
- `ARCHITECTURE.md`: the index of decisions; in "Starting and ending a step", that the entry records the settings and that `_ending()` also sets the status.
- `SECURITY.md`: nothing. Nothing more is stored, in memory nothing about faces, and nothing on disk.
- `AGENTS.md`: what the browser test runs. Nothing else: where a new setting goes is already a field and a line in `curator/pipeline.py`; the test of decision 2 tells whoever adds one about the table.

## What this design decided where the request left it open

Each with the reason and how to undo it.

1. **Folders are compared with a function, and no normal form is kept** (decision 6). Reason: `realpath()` alone can't pass the test for another case. Undo: replace the body of `same_folder()`.
2. **The table is in `curator/pipeline.py`, and only `type` and `pairs` make anything outdated** (decision 2). Reason: that is the owner's decision, and the other lines describe what the code does today. Undo: change a line of the table; the test per field then says what follows.
3. **The words of the note** (decision 3), and that "Cull changed" wins if both apply. Reason: the existing sentence stays word for word. Undo: one expression in `run_rank`.
4. **Without a complete Cull, a Rank that doesn't build on Dedup uses the selected dates** (decision 3, spec `date-range`). Reason: it is what the rule "the range of the Dedup that it builds on" already says, and what happens today when Dedup is outdated. Undo: let `range_from()` ask only whether Dedup is complete and not outdated.
5. **`api_ranges` uses the held settings** (decision 3). Reason: they are what the next start sends. Undo: the argument of one call.
6. **Dedup's numbers leave out every photo with a problem, also one that changed while it was measured, and only in the final status** (decision 4). Reason: Cull's count does the same; the stopped status is not the final one. Undo: the one expression.
7. **The text for what is no `Exception`** is its class name, and then its own text (decision 5). Reason: the spec asks for "Error" and the reason, and such a thing often has no text, or only a number. Undo: one line.
8. **`finish_problem()` and `api_ranges` compare in the new way too** (decision 6). Reason: one rule for every comparison; "Rank this folder first" would be false for a ranked folder in another spelling. Undo: put the two comparisons of text back.
9. **The signatures of the `run_…` functions stay** (decision 1). Reason: the smallest change for the tests that call them. Undo: not needed.
10. **The line above the photos also has the reason "Cull changed"** (decision 7), which was only in Rank's status before. Reason: the cases are meant to behave the same. Undo: fill `without_dedup` only if Dedup isn't `outdated`.
11. **An equal name still replaces the ranking** (decision 6), also if the link points to another folder since. Reason: the page compares names. Undo: the first half of that condition in `empty()`.

## Risks / Trade-offs

- [A test builds a Rank on a Dedup with another file type or pair setting without meaning to] → The fixtures `dedup` and `rank` of `tests/conftest.py` make their `Settings` from the held ones and their arguments, and don't put them in place. A test that gives `type` or `pairs` to one and not the other now gets Cull's photos. A search found only `test_the_pair_setting_was_changed_after_dedup`; the whole suite at the end shows others, and each is corrected with the reason in the pull request.
- [Another case of the folder's name, and the saved data] → Where the system ignores case, the saved data still has a key per spelling, as today: marks and accepted crops that were saved for `…/photos` are not found for `…/PHOTOS`. Rank then uses Cull's list from memory, which has the marks in it, but People Coverage reads the marks of its own spelling. That is no worse than today, where such a Rank ignores Cull altogether, and only a typed folder or another program can spell a folder so. Named in the pull request for the owner; a fix is a change of the store's key, which needs an upgrade of saved data.
- [A file type that selects the same photos, such as "JPG only" in a folder with only JPG files] → Rank leaves Dedup aside there too, and says so. The comparison is of settings and not of photos, which is what the owner decided; a scenario of the spec says it.
- [A link that points to another folder while its page is open] → The answers and the photos' paths keep the name, so the pictures of old results that are still shown can be missing or those of the other folder. That is as before this change. No step builds on such a result.
- [`state['places']` grows with each folder] → One short text per folder that a step was started for, in memory, until the app closes.
- [`samefile()` and a folder that is gone] → It can't look, so the folders count as different, as today.
- [A folder that is replaced by another one with the same name between two steps] → Equal text counts as the same folder without a look at the disk, as today.
- [The comparison looks at the disk] → Only when the texts differ, which for a folder behind a link is always, and then a few calls per comparison. No loop over photos compares folders.
- [A mark while a model loads] → Unchanged: the dates are decided in `empty()` and the choice of photos in `run_rank`, as today.
- [The note is longer than the status line] → It is one of several parts that Rank's status already joins, and shorter than the one for People Coverage.
- [A reader of `state` in a test expects `range`] → A search found none: the tests read `range` from answers. `tests/step_helpers.py::session()` copies the entry with its new field.

## Migration Plan

Nothing is stored, so nothing is migrated. Rollback is reverting the commits, last first; commit 1 can stay without the others.

## Open Questions

None.
