# Design

## Context

See proposal.md for why. What shapes the approach:

- A removal is held in memory today, in two sets of paths: `excluded` (Rank: the next photo moves up) and `taken_out` (Finish: nothing does). `empty()` clears both when Rank starts.
- What the user decides about a photo is saved per file in its folder, in one SQLite file. Tiers set by hand (`mark`) are the model: a row that belongs to a `photo` row, and goes with it when the photo is replaced.
- Deciding is pure: `decide.py` and `coverage.py` get values and open nothing. The page and `run()` must call the same rules.
- On the page, each step is a request of its own and builds on what the session holds of the earlier ones. Rank takes its photos from a Dedup that still fits, or else from Cull, or else from the folder.
- After a complete Rank, almost every photo of the folder has a score: the photos that can be selected are in `scores`, and all others in `left_out`.
- The decisions that were confirmed are in the proposal. Its open questions are answered here, in decisions 4, 6, 7, 9 and 10, each as the proposal suggested.

## Goals / Non-Goals

**Goals:**
- One saved fact per photo, "included" or "removed", that every step and `run` follows in the same way.
- No new measurement and no new version: a decision only changes what is decided from saved values.
- A change of a decision is shown at once where that needs no measuring, and otherwise the page says which step to run.

**Non-Goals:**
- Undoing one removal from Cull, Dedup or People. Restoring stays where removing is: in Rank and Finish.
- An included photo that is outside the dates, of another file type, the other half of a pair, or unreadable is not selected. The page and `run` say so.
- Regrouping in Dedup because of a decision. The groups stay as they were measured.

## Decisions

### 1. One table, one row per photo

A new table `decision (photo, choice)` with `choice` in `included`, `removed`, and the photo as its key. So a photo can't be both, and the later decision replaces the earlier one without a rule of its own. Format 5 adds the table and changes nothing else, so older data is taken over as it is. A photo that is replaced by another file loses its decision with its row, as it loses its mark.

*Instead of* two tables, or a column in `mark`: a mark is a tier for Cull, and a decision is about the selection. Keeping them apart keeps "Include beats a tier of blurry, and the mark stays" a rule and not a migration.

Nothing about faces is added. `SECURITY.md` and `README.md` name the decisions with what is stored, and say that "Restore all" and including again undo them.

### 2. The rules take the decisions as arguments

The deciding modules get two sets of names, `included` and `removed`, and never read them:

- `decide.kept()`: the photos that Cull keeps are those that are not blurry, and those that are included.
- `FastBatchDeduplicator.standing()`: the photos that stand for a group are its included ones that were grouped as photos that can be selected, or else its sharpest. `Analysis.best()` and the group that `select()` and People Coverage see follow from it.
- `decide.chosen()`: the standard selection. Included photos first, then the best of the rest up to N, all of it ordered by score. With N or more included photos, only those.
- `decide.left_out()`: an included photo that is marked blurry by hand is not left out.
- `decide.select()`: a removed photo gets the reason `removed`, and a selected one that is included gets the detail "you included it".
- `coverage.choose()`: included photos are in the selection before step 1, and no later step takes one out.

`run()` reads the decisions from the store once, and the steps of the page take them from the session, which holds them per folder (decision 5). The methods of `Analysis` that need them get them as arguments.

*Instead of* letting `Analysis` read the store inside each method, as `tiers()` does for marks: the page needs the same answer from values it already holds, many times a second.

### 3. Removed means "never selected", and nothing more

A removed photo is taken out of the scores before the selection is made, in `run()` and on the page. It stays in its group, and no other photo of the group takes its place. With People Coverage, it counts as left out by the user, as a photo removed in Rank does today.

*Instead of* leaving it out before Dedup, so that the next sharpest photo of a burst moves up: that would regroup because of a decision, and who removes a photo of a burst usually doesn't want the shot. Who wants another frame includes it (decision 4).

### 4. An included photo replaces its group's pick without regrouping

The groups and the photo that each new photo is compared with stay those of the sharpest photos. Only which member is handed on changes. So including never changes which photos are similar, and a Dedup that ran before still fits.

Two included photos of one group both stand for it. People Coverage still counts the group once.

### 5. The session holds the decisions per folder, and the answers carry them

`state['decided']` has `{place: {name: choice}}`, read from the store when a step starts for a folder and after every change. Everything that is decided on the page reads it from there.

Every answer that lists photos (`/api/progress/<step>`, the ranking, `/api/people`) has `decisions`: the paths of the included photos and those of the removed ones, as two lists, for the folder of that step. The script keeps the included ones of the last answer and looks a photo up by its path. Two lists, and not one map from a path to its choice: the fields of every answer are fixed and tested, and paths as keys would not be. So the large view shows the right button in every step without a request of its own, and a reload gets them with the first answer.

*Instead of* a route that returns the decisions of a folder by its name: any page in the browser could send it, and looking a name up can make the system contact another computer ([results-record-settings]).

One route, `POST /api/decision`, with `path`, `choice` (`included`, `removed` or null) and the `step` it was made in, which only counts for a removal in Finish (decision 7). With `{"restore": true}` in place of these, it takes back all removals of the ranked folder, and leaves the included photos as they are. Its answer is the ranking, as for every other change of the selection. `/api/exclude` and `/api/restore` go: the script is the only caller. The route only accepts a photo that one of the steps holds under the path of the request, so a request can't add rows for files the app never looked at. The decision then reaches every step that has the folder, also under another name such as a link: only the folders of the steps are compared, and the path of the request is never looked up.

`_marks_lock` is held while a decision is saved and shown, and while Cull and Dedup publish what they keep. So a decision is either in the list that a step publishes, or changes that list, as a mark is today. For that, the function that makes Dedup's cards is in `web/session.py`, where a decision can call it: `session` doesn't know `steps`.

### 6. What a change of a decision does at once, and what needs a Start

Nothing is measured when a decision changes ([add-finish-step], decision 2).

- **Cull** recalculates `kept` of that card. A Dedup remembers which photos Cull handed on when it took them (`from_cull`), and Rank builds on it only while Cull hands on the same ones. So after an inclusion that changed them, the next Rank builds on Cull and says so, and after taking it back, on the Dedup again. Marks by hand follow the same rule now: before, one mark outdated the Dedup for good, also if it was set back. A tier that is set by hand while its photo is included changes nothing that Cull hands on. If the inclusion is taken back later, Cull hands on other photos than Rank took, and the ranking says that Cull changed. The ranking that is shown doesn't say that Cull changed: its note about the included photos (below) already says to run Rank again, and two notes for one click would be one too many.
- **Dedup** recalculates which photos it kept, and its cards, from the groups it has.
- **The ranking** selects again at once. An included photo that Rank scored as one that can be selected takes its place now. A removed one leaves now. The count of removed photos is of all removed photos that are in the ranked folder, also of those that this ranking would not have selected, because "restore all" takes all of them back. A photo that is gone from the folder is not counted: nothing can bring it back. The ranking also says whether nothing is selected because the user removed it (`all_removed`), so that the page doesn't say so for a list that is empty for another reason.
- **Not at once:** an included photo that this ranking doesn't have among those that can be selected (a blurry one, one that was not its group's pick, one without a score), and the undoing of such an inclusion. Then the ranking says "You changed which photos are included" and to run Rank again. Rank remembers which names it has only because of an inclusion, or lacks because of one, so that undoing an inclusion that changed nothing gives no note.

*Instead of* putting every included photo with a score into the selection at once: its group's pick would stay next to it until the next Start, and the page would show another selection than `run`.

### 7. The gap in Finish is not saved

`taken_out` stays in memory: the paths that were removed in Finish since the ranking was made. The selection is made without the other removed photos, and then these are dropped from it. Start in Rank empties `taken_out`, and a restart does too. The photos stay removed, and the selection is full again. `excluded` goes: it is the saved removals without `taken_out`.

This replaces the part of [add-finish-step], decision 13, that says "Start in Rank clears both", and the scenario "Ranking again" of `finish-step`.

### 8. Included photos that can't be selected are named

Rank records, for the included photos of the folder that it could not take, why: another file type, the other half of a pair, outside the dates, or unreadable. The ranking answer has them (`included_out`), and Rank and Finish list the first three. `run` counts them in its message, and each photo of its result has `decided`.

With more included photos than N, the ranking answer says so (`only_included`), and the page explains why the selection is larger than TOP N. This replaces "The selection SHALL never have more than N photos" in `people-coverage`, which comes from [people-coverage].

### 9. Faces are ordered where the people are made

`people.best_first()` orders the samples of each person by a score that it is given, best first, and leaves those without a score behind them in their order. `/api/people` passes the weighted scores of the ranking if it is of the same folder, for the people and the ignored people. The sections "Only partly visible" and "Too small to compare" are not people, and stay in the order of the photos.

### 10. Export names are decided before the first file is written

`export.names_for()` returns the final name of every photo before the export starts, so the names don't depend on which worker is faster or which photo fails.

- With the rank: `001_name`, as today.
- With original names: every photo whose name no other photo has keeps it. Names are compared without case and in one Unicode form, because macOS and Windows do. Of photos with the same name, the best ranked keeps it. Each other one gets ` 2`, ` 3` and so on before the extension: the first that no photo of the export has, also not as its own name. The result has a note for each.

`original_names` is a field of `Settings` next to `profile`, so that `run` records it, and like `profile` it is not in `SETTINGS`: the export's request names it, and the app doesn't hold it. The page remembers the checkbox in the browser, as it remembers the profile.

This replaces "File names SHALL start with the rank" of `photo-export`, from [read-only-originals].

### 11. Rank and People remember when their photos were taken

Finish and People can be ordered by date, oldest first. Dates are not saved ([cull-date-range]), so Rank and People read them when they start, as a step with a range of dates does, and hold them with their results. The app already knows most of them from the slider in Cull, and reads only the others. A photo whose date can't be read counts as one without a date, and comes last. A Rank with People Coverage, which finds the people itself, hands its dates to People with them. Reading the dates is not part of a step's remaining time: that only counts from when the step starts on its photos, also for Cull and Dedup with a range of dates.

- **Finish:** each card of the ranking has when its photo was taken, and the script orders what it shows. The order is a way of looking at the TOP N, like the filters of Finish: the app doesn't hold it, and the ranks, Rank and the export don't change. The page remembers it in the browser, as it remembers the profile of the export.
- **People:** the page asks for an order, and the app says which one it used and whether the folder is ranked. Without a ranking it uses the dates, and the page doesn't offer the order by rank. The page remembers this order in the browser too, apart from the one of Finish. `people.oldest_first()` is next to `best_first()` (decision 9).

*Instead of* reading the dates when the user asks for the order: the answer that lists the photos would have to open files, which no answer of the page does.

The large view only acts on the photo that it shows, so its "Restore all" goes. The one next to the number of removed photos stays.

## Risks / Trade-offs

- [Real data is upgraded by a branch with format 5, and an older version then refuses it] → Work with `PHOTOCURATOR_DATA` set. The tests redirect the data folder already.
- [A removal that is forgotten about, because it now outlasts a restart] → Rank and Finish always show "Removed N · restore all" while there is one, and `run` says how many photos were removed by the user.
- [A note "You changed which photos are included" that asks for a Rank that changes nothing] → Only for an inclusion that Rank doesn't already have, and for undoing one that made a difference (decision 6).
- [An export with original names loses the order of the ranking] → It is the user's choice, off by default, and the help text says what the rank in the name is for.
- [Two windows] → A decision made in one reaches the other with its next answer that lists photos. Until then its button can show the old state; pressing it sends the choice that the button names, so nothing is toggled blindly.

## Migration Plan

Format 5 only adds a table. There is no way back to format 4 with the same file: an older version says that a newer one is needed, and changes nothing. Removals that were only in memory are gone with the restart that installs the new version, as they were with every restart before.

[add-finish-step]: ../archive/2026-12-29-add-finish-step/design.md
[cull-date-range]: ../archive/2026-12-30-cull-date-range/design.md
[people-coverage]: ../archive/2026-12-28-people-coverage/design.md
[read-only-originals]: ../archive/2026-12-27-read-only-originals-and-export-profiles/design.md
[results-record-settings]: ../archive/2027-01-01-results-record-their-settings/design.md
