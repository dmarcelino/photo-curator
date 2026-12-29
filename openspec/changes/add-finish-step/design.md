# Design

## Context

See `proposal.md` for the motivation. What shapes the approach, as of commit `a1ce67d`:

- The page and its routes are in `photo_curator.py`. The steps are tabs that share one gallery, one sidebar and one large view.
- The app keeps the last ranking in `state['rank']`: scores, photos, accepted crops, suggestions, and what People Coverage needs. `POST /api/weights` makes the TOP N from it again without measuring anything.
- Only the page forgets it: `activateStep()` empties the gallery with every change of the step. With People Coverage on, it already asks for the TOP N again when the user goes back to Rank.
- `run_rank()` does it all in one go: scores, faces, sharpness of faces, and bodies. So stopping the search for crops counts as stopping Rank.
- The command line has its own path, `pipeline.run()`, which already treats the search for bodies as a separate part.
- Running Cull or Dedup again makes the page forget which folder was ranked. Marking a photo by hand in Cull doesn't, and only People Coverage follows such a mark at once.

## Goals / Non-Goals

**Goals:**

- One ranking on the server and one way to show it, used by both steps.
- The next improvement, brighter faces, needs a switch, a measurement and a way to show it, and no new place on the page.

**Non-Goals:**

- A general system for improvements. There is one now, and the second one will show what they have in common.
- Splitting `photo_curator.py` into several files.
- Keeping the ranking on the page after a reload. As before, the user then starts Rank again, which reuses what was measured.

## Decisions

### 1. One step for improving and exporting

Finish has both, because the user should see the photos as they will be exported, next to the button that does it. The export profile also decides whether accepted crops apply.

*Alternative:* two steps, Edit and Export. Rejected for now: the export is two fields and a button, and those who improve nothing would have an extra step. If sliders or editing by hand are added later, this is worth another look.

*Alternative:* an export button that is always at the top right, as in Aftershoot. Rejected, because in Cull and Dedup there is no TOP N yet, so it isn't clear what it would export.

### 2. Rank and Finish show the same ranking

The page gets one function that says whether a step shows the ranking, which is true for Rank and Finish. It replaces the comparisons with `'rank'` in the gallery, the large view, removing photos and the answers of requests.

When one of the two is opened and the chosen folder is the ranked one, the page asks for the TOP N with `POST /api/weights`, as it does now with People Coverage. Otherwise it shows the explanation of the step. In Finish, that says that Rank comes first.

*Alternative:* keep the list only on the page. Rejected, because ignoring people, moving the slider in People and marking photos in Cull can change the selection meanwhile.

### 3. What each step shows

| | Rank | Finish |
|---|---|---|
| Sidebar | weights, TOP N, People Coverage | improvements, export |
| Card | whole photo, score, "For coverage" | accepted crop, "Crop suggested" or "Cropped", "For coverage" |
| Above the photos | who appears | who appears, and how many suggestions there are, with "Review" |
| Large view | whole photo with scores | whole photo next to its crops, without scores |
| Remove and restore | yes | yes |

Rank shows whole photos because the scores are for the whole photo. So the answer has the thumbnail of the whole photo and, separately, the cropped one, and the page chooses.

Who appears is shown in Finish too, because removing a photo there can leave someone out.

### 4. Looking for improvements is a step of its own

The server gets the step `finish`, with the same routes for running, stopping and progress as the others. `run_rank()` loses its part for bodies, and looks for faces only for People Coverage.

`run_finish()` looks for faces in all photos of the ranking, and then for bodies in those with distant people. What Rank or People measured before is reused. Its progress returns the ranking too, so suggestions appear while it runs, and can be accepted.

It is refused if nothing is ranked, if the ranking is of another folder, if Rank or the search is running, if nothing is switched on, or if a model file is missing.

*Alternative:* only look in the TOP N. It would be faster the first time, but every other weight could need another search. In the measurements for the change `suggest-crops`, 250 photos took 5.6 s for bodies in all of them, and real folders have few candidates.

### 5. The search belongs to one ranking

What is found is kept in one object in the ranking: the suggestions, and whether the search is complete. Rank replaces this object when it starts. The search only writes to the one that it was started with, so a late result never gets into a newer ranking.

It works on the same photos as the ranking, not on a new list of the folder. `Analysis` gets an option for that. A photo that was changed since is then reported as one that couldn't be searched, as for the other steps.

### 6. Ranking from before a change

- **Cull or Dedup ran again:** as before, the page no longer shows the ranking. Rank and Finish ask to run Rank. That takes a moment only, because the photos are measured already.
- **A photo was marked by hand so that it is kept or no longer kept:** the ranking gets a flag, and Rank and Finish show the TOP N with a note. Rank clears the flag. The export stays possible, and exports what the page shows.

The note says that the TOP N *can* be out of date, because the change may concern a photo that wouldn't be selected anyway.

*Alternative:* apply such marks to the TOP N at once. Rejected, because a photo that is kept again has no score as a selectable one, and the groups of Dedup would also have to follow. Rank does all that already.

### 7. Buttons

- **Start** in Finish looks for improvements. It is only there if one is switched on.
- The button for the export is in the part of the sidebar that never scrolls, and says "Export 38 photos". It uses the number of photos on the page, not the setting for TOP N.
- It can be used during the search, because that doesn't change the TOP N. An export uses its own copy of the list and of the accepted crops.
- As before, progress and "Stop export" are visible in every step while an export is running.

### 8. God Mode

It runs Cull, Dedup and Rank, then opens Finish, and starts the search there if an improvement is switched on. Before it starts, it checks the model files, and opens the step in which the missing one is needed: Rank for People Coverage, Finish for crops.

If Rank finds nothing, it stays there, because the reason is shown there. If the user stops it, it stays in the step where it was stopped.

### 9. Tests

- The tests for crops on the page run the step `finish` after Rank. What they check about suggestions, accepting and exporting stays the same, which shows that nothing else changed.
- Changing between steps is code in the page, and there are no automated tests for that so far. It is checked in the browser, with the cases in `tasks.md`.
- The comparison of the page with `run` stays as it is, and so do the tests for `run`.

## Risks / Trade-offs

- **[The page mixes up the steps: an answer for one arrives after the user opened another]** → The existing check for outdated requests is kept and now asks whether the step shows the ranking. Checked in the browser with quick changes between steps.
- **[Users look for the export in Rank]** → The explanation of Rank and the text after ranking say that Finish comes next.
- **[After ranking again, suggestions have to be looked for again]** → Everything is saved, so that takes a moment, and Finish says so. Accepted crops are always there.
- **[Two starts instead of one for those who don't use God Mode]** → Only with improvements switched on. In return, Rank is faster and the search can be stopped on its own.
- **[Five tabs in a narrow window]** → Checked at 420 and 700 pixels.
- **[Screenshots in the README show the old Rank]** → They already differ from the current page. New ones are not part of this change.

## Migration Plan

Nothing is migrated. Saved data, accepted crops, and the export profile and folder that the browser remembers stay valid. A page that was open during the update has to be loaded again. To go back, use the earlier version with the same data.
