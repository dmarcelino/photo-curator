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
| Remove | the next photo takes its place | nothing takes its place |
| Restore | yes | yes |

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

- **Rank was stopped early, or failed:** Rank and Finish say how many photos were scored. Before Finish existed, leaving Rank cleared such a ranking, so nobody could take it for a complete one.

*Alternative:* apply such marks to the TOP N at once. Rejected, because a photo that is kept again has no score as a selectable one, and the groups of Dedup would also have to follow. Rank does all that already.

### 7. Buttons

- **Start** in Finish looks for improvements. It is only there if one is switched on.
- The button for the export is in the part of the sidebar that never scrolls, and says "Export 38 photos". It uses the number of photos on the page, not the setting for TOP N.
- It can be used during the search, because that doesn't change the TOP N. An export uses its own copy of the list and of the accepted crops.
- As before, progress and "Stop export" are visible in every step while an export is running. The progress moved from the panel to the part that never scrolls, because in Rank it would be below the visible part.

### 8. God Mode

It runs Cull, Dedup and Rank, then opens Finish, and starts the search there if an improvement is switched on. Before it starts, it checks the model files, and opens the step in which the missing one is needed: Rank for People Coverage, Finish for crops.

If Rank finds nothing, it stays there, because the reason is shown there. If the user stops it, it stays in the step where it was stopped.

### 9. Tests

- The tests for crops on the page run the step `finish` after Rank. What they check about suggestions, accepting and exporting stays the same, which shows that nothing else changed.
- Changing between steps is code in the page, and there are no automated tests for that so far. It is checked in the browser, with the cases in `tasks.md`.
- The comparison of the page with `run` stays as it is, and so do the tests for `run`.

### 10. Found while building it

- **Cull shows its result again when the user goes back to it.** So far, every change of the step emptied it, so a photo could only be marked after Cull had run again, and then the ranking was gone. The note from decision 6 would never have appeared. The page now keeps what Cull showed last, and measures nothing for it.
- **Choosing another folder in Rank or Finish updates the view at once**, so that the photos of the first folder don't stay under the name of the second one.
- **God Mode stops if another folder is chosen while it runs**, also during its last step, and then the photos of the first folder are no longer shown. Otherwise it would go on with the other folder in the middle, and Finish would have no ranking for it.
- **The steps are real buttons now.** Before, the keyboard couldn't reach them.

### 11. Exports go to Downloads by default

The owner asked for this during the trial. An empty output folder now means a new folder in Downloads, called `2026-12-29_Photo_Curator_Photos`, with the photos directly in it. The next one on the same day gets a number. The page only sends that nothing was chosen, and the app adds the date when the export starts, so a page that stays open overnight doesn't use the date of yesterday. An empty field is remembered like any other choice.

A page can't find out where the browser saves its downloads. So the app uses the Downloads folder of the system, also if it was moved on Windows or has another name on Linux.

If the remembered folder is gone, the page says so and empties the field. The user has to press Export again, so photos never go to another place than the page said. A folder that was typed or just chosen stays in the field, so that a typing mistake can be corrected.

*Alternative:* the date in the name of every export. Rejected, because in a folder that the user chose, the name of the photo folder and the profile say more.

### 12. Several photos are converted at the same time

The owner found the export slow. It now converts as many photos at once as the steps measure: half of the processor cores, at most eight. The loop that hands photos to the workers was part of `pipeline.py` and moved to `workers.py`, because the export needs it too.

- The files are the same, byte for byte, and failures and notes are still listed by rank.
- When the user stops, photos in progress are finished and counted. With one at a time that was one photo, now it is up to eight.
- **Exact copies are still made one by one.** The disk limits those, and eight at a time took longer: 0.4 s instead of 0.15 s for 24 files of 14 MB.

With 24 generated JPEG files of 40 megapixels on the owner's Mac, which has 18 cores:

| Photos at once | 1 | 2 | 4 | 6 | 8 | 9 |
|---|---|---|---|---|---|---|
| Time | 30.7 s | 16.1 s | 8.7 s | 6.5 s | 5.3 s | 5.3 s |
| Highest memory use up to then | 1.0 GB | 1.6 GB | 2.7 GB | 4.0 GB | 5.0 GB | 5.4 GB |

So it needs more memory for a short time. RAW files that have to be developed were not measured.

### 13. Removing means something else in Finish

At first, removing did the same in both steps. The owner found in use that this is wrong in Finish: whoever takes a photo out there has looked at the others and doesn't want a new one. In Rank it is about the best N, so the next one still moves up.

The app keeps the two kinds apart. Photos removed in Rank are left out before the best N are chosen, and those removed in Finish are taken out afterwards. That is why they also stay out with another TOP N or other weights. "Restore all" brings back both kinds, and Start in Rank clears both, as before.

With People Coverage, the selection is made as if the photo was still in it, so the other photos stay. Only then the app checks who no longer appears.

*Alternative:* never replacing a removed photo. Rejected by the owner, because in Rank they expect N photos.

## Measurements

`tests/benchmark.py` with the 250 generated photos of 12 megapixels on the owner's Mac, one round, both versions one after the other. As in the change `suggest-crops`, every photo got a prepared person who is far away, so bodies were looked for in all 250.

| | Before this change | Now |
|---|---|---|
| Rank for the first time, without crops | 1.6 s | 1.6 s |
| Rank with suggestions switched on, scores known | 13.6 s for faces and 5.6 s for bodies | 0.0 s, no photo decoded |
| The search in Finish | – | 19.2 s for faces and bodies |
| The search again | – | 0.1 s, no photo decoded |
| Together, for the first time | 19.2 s | 19.2 s |

## The owner's trial

On 2026-12-29, the owner used the page with a folder of their own, from Cull to an export of 50 photos, and went back to Rank in between. They also looked for crops, and accepted or undid some. Their verdict before the export: good, apart from the missing model. After it, they asked for another default output folder.

- **The model for crop suggestions was missing**, and the page only named a command to install it. The owner says that this should not happen. That is how `crop-suggestions` and `offline-operation` specify it, so it needs a change of its own.
- **An export goes to a folder with the date in Downloads**, unless the user chooses another one. That is decision 11.

## Risks / Trade-offs

- **[The page mixes up the steps: an answer for one arrives after the user opened another]** → The existing check for outdated requests is kept and now asks whether the step shows the ranking. Checked in the browser with quick changes between steps.
- **[Users look for the export in Rank]** → The explanation of Rank and the text after ranking say that Finish comes next.
- **[After ranking again, suggestions have to be looked for again]** → Everything is saved, so that takes a moment, and Finish says so. Accepted crops are always there.
- **[Two starts instead of one for those who don't use God Mode]** → Only with improvements switched on. In return, Rank is faster and the search can be stopped on its own.
- **[Five tabs in a narrow window]** → Checked at 420 and 700 pixels.
- **[Screenshots in the README show the old Rank]** → They already differ from the current page. New ones are not part of this change.

## Migration Plan

Nothing is migrated. Saved data, accepted crops, and the export profile and folder that the browser remembers stay valid. A page that was open during the update has to be loaded again. To go back, use the earlier version with the same data.
