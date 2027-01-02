# Architecture

Why the code is as it is, what its words mean, how the files of the page work together, how a step of the page starts and ends, and how `curator/` is layered. Where things go is in [AGENTS.md](AGENTS.md), and what the app does is in [openspec/specs](openspec/specs).

## Decisions that still hold

Each links to the archived design with the reasons. Those designs are history: where a later change replaced a part, it says so here.

**Photos and data**
- The photo folder is never written to. The code that moved photos was removed, not guarded. [read-only-originals]
- Every export goes to a new folder outside the photo folder. [read-only-originals] Without a chosen folder, the page uses a new one in Downloads [add-finish-step], and `run` exports nothing and only lists the photos. [shared-analysis-core]
- What was measured and what the user decided about photos is saved in one SQLite file in a private data folder. [shared-analysis-core] This replaced the files in the temporary folder of [read-only-originals].
- Measurements belong to a photo's content, so they survive renaming and moving. What the user decided belongs to the file in its folder. [shared-analysis-core]
- What the user includes or removes is saved for each photo, and every step and `run` follow it. Including wins over what the app judges (blurry, similar, score, People Coverage), but not over the filters that the user sets (file type, RAW+JPG, dates). [include-and-remember-removals]
- The name of every exported file is decided before the first one is written: with the rank in front, or only the photo's name if the user asks for that. [include-and-remember-removals] This replaced the names that always begin with the rank, in [read-only-originals].
- The names of all measurements made from faces begin with `faces:`, so that they can be deleted together. [find-people]

**Measuring and deciding**
- The page and the command line share `curator/`. Measuring is slow and saved, deciding is fast and opens no file, except that Dedup measures more (`orb`) when two photos are hard to tell apart. [shared-analysis-core] The dates for a range are not saved, and read again after a restart. [cull-date-range] Rank and People read them when they start and hold them with their results, for the order by date in Finish and People: no answer of the page opens a file for them. [include-and-remember-removals]
- Several photos are measured at the same time in threads, not processes. Workers only measure, and the thread of the step uses the results in the order of the photos. [parallel-analysis] Exports use the same workers, which also write the files. [add-finish-step]
- A range of dates limits the work: photos outside it are not measured. The app decides which range a step uses, not the page. [cull-date-range]

**Models and people**
- Only `faces.py` and `bodies.py` know how to use a model. The rest works with their entries. [find-people] That design names only `faces.py`; `bodies.py` came with [suggest-crops].
- Every model file is checked against a fixed checksum whenever it is loaded. [find-people] The small ones are part of the app, and only the one that tells faces apart is downloaded, on request: from the page or with `models install people`. [include-small-models] Before, all of them had to be installed, and only with a command: those for faces in [find-people], and a separate pack in [suggest-crops].
- People have no lasting identity. The user ignores faces, and a person is ignored only if all their faces are. [find-people], [ignore-people]
- People Coverage is an option of the selection. It can miss someone who would have fitted in, so the app says "not covered" and never that it is impossible. [people-coverage] How many photos of each person it aims for is a number with fixed limits, and 0 is off. [photos-per-person] This replaced the switch (decision 1) and the stop at two appearances (decision 4) in [people-coverage].

**Rank and Finish**
- Both show one ranking, and a search for improvements belongs to the ranking it was started with. [add-finish-step]
- Suggestions never change the selection, and none is used before the user accepts it. [suggest-crops]
- Only the TOP N is searched for improvements. [brighten-dark-faces] This replaced the search of the whole ranking in [add-finish-step] and of the whole folder in [suggest-crops].
- An accepted crop or brighter version is saved with its own numbers, so that later rules don't change it. [suggest-crops], [brighten-dark-faces]
- Filters in Finish only change what is shown, not the TOP N or the export. [finish-suggestion-filters]
- A removed photo stays removed when Rank starts and after a restart. Only the gap that a removal in Finish leaves is forgotten then. [include-and-remember-removals] This replaced the start of Rank that brought all removed photos back, in [add-finish-step] (decision 13).
- The selection has at most N photos, unless the user included more: then it has those, and no others. [include-and-remember-removals] This replaced "never more than N" in [people-coverage].
- A decision about a photo measures nothing. What can't follow at once, such as an included photo that the ranking doesn't have, waits for the next start of Rank, and the ranking says so (`included_changed`). [include-and-remember-removals]

**Steps of the page**
- Only one of Cull, Dedup, Rank, Finish and People runs at a time, and all of them start and end in the same way. [one-way-to-start] This replaced the refusal of only a search in [add-finish-step] (decision 4), and the two steps at once that [parallel-analysis] accepted as a risk. A missing model still refuses the start, as in [people-coverage] (decision 7), but the step is claimed before the model is loaded. Whatever ends a step, except a Stop, gives it a status that begins with "Error" [results-record-settings], which in [one-way-to-start] (decision 4) only an `Exception` did.
- God Mode goes on only after a step that finished. [one-way-to-start] In [add-finish-step] (decision 8), it only stayed in a step that the user stopped.
- The app holds the chosen folder, the settings and the last ranking, and the page shows them when it is loaded and when it follows a step. [page-follows-the-app] This replaced the page that kept its own options while it followed a step, in [one-way-to-start] (decision 7).
- A setting is defined once: its default in `Settings`, and its limits in `SETTINGS`, both in `curator/pipeline.py`. The page and the command line take them from there. The app holds all settings as one value, and refuses a request with one that can't be used before it looks whether a step runs. [one-definition] This replaced the defaults in the page's markup, in [keep-settings] (decisions 2 and 6), the settings that only the page had, in [page-follows-the-app] (proposal, item 4, and decision 1), and the order of the checks in [one-way-to-start] (decisions 3 and 5).
- A request of the page that only asks for the selection has the settings that were changed in that window, and no others. [one-definition]
- A result remembers the settings that it was made with, with its dates, and `MAKES_OUTDATED` in `curator/pipeline.py` says for each setting which results a change makes outdated. Only the file type and the RAW+JPG setting do, for Dedup. [results-record-settings] The settings took the place of the range that each step remembered, in [cull-date-range] (decision 7) and [one-way-to-start] (decision 2), and that each function put into its settings itself, in [one-definition] (decision 7).
- Folders are compared with `same_folder()` in `curator/folders.py`, not by their names, and no name is rewritten. A result is of the folder that its name meant when the step started. [results-record-settings]
- `GET /api/ranges` looks no folder up on the disk, because another page in the browser can send it, and looking up a name can make the system contact another computer. [results-record-settings]

## Terms

- **Alike**: how similar faces must be, on average, to count as one person. Not Dedup's `similarity`, which is about photos.
- **Coverage**: People Coverage, the optional selection that tries to show everyone who was recognised and is not ignored, in as many photos as the user chose (`each`). Someone is covered with one photo, and `reached` counts those who appear at least `each` times. Similar photos are one appearance.
- **Entry**: one or more models that belong together, with an id, a version and their files. `CURRENT` in `faces.py` and `bodies.py` is the one in use.
- **Finder**: the entry `FINDER` in `faces.py`, which finds faces but can't tell them apart. The search for improvements uses it.
- **Group**: photos that show the same shot, as found by Dedup. The sharpest one stands for the group, or the included ones in its place (`standing()`). In `people.py`, a group is the faces of one person.
- **Included**: the user wants this photo selected, whatever the app judges. Saved for the photo in its folder, until the user takes it back. A photo is included or removed, never both: the later decision counts.
- **Left out**: has two meanings. In `decide.left_out()` and `coverage.py`, the user left the photo out: marked blurry by hand and not included, another file type, or the other half of a RAW+JPG pair. For `coverage.py`, a removed photo counts too. In `dedup.py` and the ranking of the page, it is any photo that can't be in the standard selection.
- **Mark**: a tier that the user set by hand. It wins over the measured one.
- **Measurement step**: something that is measured and saved under a name and a version, such as `cull`, `orb` or `faces:…`. Not the same as the steps that the user sees: Cull, Dedup, Rank, Finish.
- **Range**: the dates between which photos are used. Both ends belong to it, and an end can be open. A photo without a date only belongs to the full range.
- **Removed**: taken out of the selection by the user, and saved for the photo in its folder until the user restores it. The next photo moves up. Only after a removal in Finish, nothing does (`taken_out`), until Rank starts again or the app ends.
- **Session**: photos without a long gap between them, one stop of the slider in Cull. Older designs also use the word for the time that the app runs.
- **Tier**: `sharp`, `soft` or `blurry`, from Cull or set by hand. A blurry photo can't be in the standard selection, unless it is included.
- **TOP N**: the selected photos, best first, at most N, or all included ones if those are more. The setting is `top` in `Settings`, and `topn` in a request and in the script of the page.

## The files of the page

What the browser gets is in `web/`, as plain files without a build step:
- `web/templates/page.html` is the markup, and the only file that Flask fills in. A small script in it passes the values from the server as constants: the default and the limits of each setting, the export profiles and a few more.
- `web/static/page.css` has the styles.
- `web/static/page.js` is the script. It uses those constants, and its first run reads elements of the page. So it is loaded after both, at the end of the page, as a classic script without `defer`, `async` or `type="module"`.

The script has a copy of what the app holds. It takes the folder, the settings (`options`) and the ranked folder from `/api/state` when it is loaded, and the settings and the ranked folder when it joins a step that it didn't start and when that step ends. Before it has the app's settings, it sends none, or a start would overwrite them with the defaults. A change of a setting goes to `/api/weights` at once, with only what was changed in this window, and the answer has all settings, for what another window changed. A start sends all that the window shows. The app doesn't hold the selected dates, so those are only on the page. The script asks the app with two functions: `ask()` never fails, but gives an error also if nothing of an answer arrives for too long, and `keepAsking()` polls and gives up after three failures in a row. Some requests that only read for one view, the dates and a few others don't use them.

The request guard and the security headers apply to these files as to every answer. `copy_app()` in `packaging/build.py` puts all of `web/` and `curator/` in the bundles. The front end's Python is in `web/` too. `photo_curator.py` only starts it, and nothing imports that file: the launchers use its name. Each module may import `curator/`, and from `web/` only what the table says:

| Module | What is in it | Imports from `web/` |
|---|---|---|
| `web/app.py` | The Flask app, its port, the request guard, which photos may be served, and the routes | `steps`, `session`, `pictures`, `system` |
| `web/steps.py` | Starting and ending a step, its work, what it says meanwhile, and what runs next to any step | `session`, `pictures`, `system` |
| `web/session.py` | `state`, the fields of each step, what a step can build on, the selection that the page shows, and what the user marks, includes, removes, ignores and accepts | `pictures` |
| `web/pictures.py` | Thumbnails, previews, their addresses, and the details of a photo | nothing |
| `web/system.py` | The folder dialog, the camera cards and the recent folders | nothing |

- Only `web/app.py` imports Flask, so the rest can be tested without a request. Where a request needs a rule or a lock that is not the route's own, a function of `steps` or `session` does the work, and most of these return the answer and its status.
- `pictures` gets everything as arguments, and `session` looks up what the app remembers. `session` doesn't know `steps`. `Refused`, which refuses a request, is in `steps`, so changing the settings is there too.
- The modules use each other's names with the module, such as `session.ranking()`. Only `state` is imported by itself. So a test replaces a name in the one place that has it.

## Starting and ending a step

This is about the page. The command line has no session and doesn't use any of it. The steps are the keys of `NEW_ENTRY` in `web/session.py`, which has a function for each that returns its complete entry in `state`. No field of an entry is added later.

Before that, `api_run()` in `web/app.py` refuses a request with 400 if its folder doesn't exist or one of its settings can't be used. This is the same whether a step runs or not, and changes nothing. Then `start_step()` in `web/steps.py` starts each of them, in this order:
1. **Claim.** Under `_run_lock`, refuse with 409 if any step runs. Otherwise remember what the request says, and set `running`, `cancel`, `outcome` and `started_for`. From now on a Stop is kept, and a second start is refused.
2. **Load the models** that the step needs. If that fails, the claim is taken back, and the last results are as before.
3. **Empty** the entry, except for the fields of the claim, and remember in it the folder and the settings that the step runs with. `empty()` puts the dates into them: those of an earlier step that this one builds on, or else the selected ones. Finish gets none, because its photos are those of the ranking.
4. **Start the thread**, with the function `run_…` of the step.

`_ending()` is around the work of each `run_…` function. Whatever happens, `outcome` is set and then `running` is false. If anything but a Stop ended the step, also something like `SystemExit` that is no `Exception`, its status begins with "Error", and then has the kind of what ended it if that was no `Exception`.

`outcome` and `complete` are different facts. `outcome` says how the last run ended (`finished`, `stopped`, `failed`), for the page and God Mode. `complete`, which Cull, Dedup and Rank set themselves, says whether later steps can build on the results. A Cull that found no photo in the selected dates has finished, but isn't complete. A Rank that was stopped while it scored the photos that are left out is complete.

Rank builds on a Dedup that is complete for the folder and kept something, unless Cull was started again since then (`outdated`), or hands on other photos now than the Dedup was made from (`from_cull`), after a mark or an inclusion that was not taken back, or `outdated_by()` finds that Rank has other settings that matter. Otherwise it uses what Cull kept, and its status says why, and to run Dedup again. The ranking has the reason too (`without_dedup`), so that Finish and a page that was loaded again show it, as they show `cull_changed` and `included_changed`. Rank remembers which photos it has only because they are included, and which it lacks because others are (`taken`), so that the ranking only says `included_changed` if another start would select other photos.

The same folder can have several names, for example with a separator at the end or through a link. The app finds the results of a folder under each of them: an entry has the folder itself in `place`, as the name meant it when the step started, because a link can point to another one later. But an entry and the answers keep the name that the request had, because the script compares names as text.

An export, installing the model for People and reading the dates run next to any step. They have their own `running`, and no `outcome`. Each of their routes starts its thread and has a lock for that. Three other locks are in `web/session.py`: `_ignore_lock` for the ignored faces, `_face_lock` for the thumbnails of faces, and `_accepted_lock` for the accepted crops and brighter versions. Deleting the face data takes the first two while it holds `_run_lock`.

Four locks belong to the steps. `_run_lock` and `_settings_lock` are in `web/steps.py`, the others in `web/session.py`:
- `_run_lock` is held while a step is claimed and while face data is deleted, so that neither begins during the other. It is not held while a model is loaded.
- `_ranking_lock` is held while a request reads the last ranking, and while a start of Rank empties it. So nobody gets a part of each. No other lock is taken while it is held.
- `_marks_lock` is held while Cull reads the marks and publishes its list, while Dedup publishes what it keeps, and while a request saves a mark or a decision about a photo and shows it. So a mark or a decision is either in the list that a step publishes, or changes that list. `show_dedup()`, which makes Dedup's cards, is in `web/session.py` for that. While it is held, the saved data is used, which has locks of its own, but no other lock of the page is taken. Cull publishes at most twice a second and at its end, so a mark normally waits for one list at most.
- `_settings_lock` is held while the settings of a request are checked and put in place of the held ones, so that two requests at once don't undo each other's changes. No other lock is taken while it is held. Who reads the settings takes the whole value once, and needs no lock.

## Levels of `curator/`

A module imports only from lower levels, never from its own. The levels follow from the imports, so they don't say what a module is for.

| Level | Modules |
|---|---|
| 8 | `__main__` |
| 7 | `cli` |
| 6 | `pipeline` |
| 5 | `improvements` |
| 4 | `coverage`, `faces`, `measure` |
| 3 | `bodies`, `decide`, `dedup`, `export`, `store` |
| 2 | `brighter`, `dates`, `folders`, `models`, `ranking` |
| 1 | `__init__`, `crops`, `images`, `paths`, `people`, `sharpness`, `workers` |

Two places are higher than one would expect:
- `decide` is above `folders`, because it takes the rules for file types from there. It opens nothing.
- `store` and `export` need `brighter`, for the values of an accepted version and for the correction.

`web/` and then `photo_curator.py` are above all of them, and nothing in `curator/` imports them.

## One run, from the folder to the export

On the page, each step is a request and a thread, and in God Mode the script starts one after the other. A step makes a new `Analysis` (`curator/pipeline.py`), and builds on what the session has of the earlier steps. `build_topn()` in `web/session.py` makes the selection whenever the page asks for it, and an export is a request of its own. The session holds what the user included and removed for each folder (`decided`), read from the saved data when a step starts and after every change, and the deciding modules get it as arguments. On the command line, `run()` in `curator/pipeline.py` reads it once, and does Cull, Dedup, Rank and People Coverage with one `Analysis`, and the search for improvements with a second one that has only the selected photos. `curator/cli.py` prints the result and exports it if asked to. Both use the same measurements, deciding modules and `export_photos()`, and tests compare what they select.

[add-finish-step]: openspec/changes/archive/2026-12-29-add-finish-step/design.md
[brighten-dark-faces]: openspec/changes/archive/2026-12-30-brighten-dark-faces/design.md
[cull-date-range]: openspec/changes/archive/2026-12-30-cull-date-range/design.md
[find-people]: openspec/changes/archive/2026-12-28-find-people/design.md
[finish-suggestion-filters]: openspec/changes/archive/2026-12-30-finish-suggestion-filters/design.md
[ignore-people]: openspec/changes/archive/2026-12-29-ignore-people/design.md
[include-and-remember-removals]: openspec/changes/archive/2027-01-02-include-and-remember-removals/design.md
[include-small-models]: openspec/changes/archive/2026-12-30-include-small-models/design.md
[keep-settings]: openspec/changes/archive/2026-12-31-keep-settings-across-tabs-and-god-mode/design.md
[one-definition]: openspec/changes/archive/2027-01-01-one-definition-of-a-setting/design.md
[one-way-to-start]: openspec/changes/archive/2026-12-31-one-way-to-start-and-end-a-step/design.md
[page-follows-the-app]: openspec/changes/archive/2027-01-01-page-follows-the-app/design.md
[parallel-analysis]: openspec/changes/archive/2026-12-28-parallel-analysis/design.md
[people-coverage]: openspec/changes/archive/2026-12-28-people-coverage/design.md
[photos-per-person]: openspec/changes/archive/2027-01-02-photos-per-person/design.md
[read-only-originals]: openspec/changes/archive/2026-12-27-read-only-originals-and-export-profiles/design.md
[results-record-settings]: openspec/changes/archive/2027-01-01-results-record-their-settings/design.md
[shared-analysis-core]: openspec/changes/archive/2026-12-28-shared-analysis-core/design.md
[suggest-crops]: openspec/changes/archive/2026-12-29-suggest-crops/design.md
