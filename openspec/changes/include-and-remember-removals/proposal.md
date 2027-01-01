# Proposal

## Why

The app forgets what the user decided about a photo, and has no way to say "always keep this one". A photo that was removed in Finish is back in the selection after the next Start in Rank, and every removal is gone when the app restarts. A photo that the user wants, but that the app finds blurry, similar to a sharper one or not good enough, can only be kept by changing settings for all photos.

Two smaller things belong to the same workflow. The People view orders a person's faces by file name, so the best photos of someone are not where the user looks first. And every exported file gets its rank in front of its name, which the user can't switch off.

## What Changes

Each item says what it means for the page and for `python -m curator run`. Items marked *decided* were settled before this proposal was written. The others are in "Open questions".

1. **A decision about a photo: included, or removed.** Every photo is included, removed or neither. The large view, which Cull, Dedup, Rank, Finish and People share, gets a button "Include". Removing stays where it is, in Rank and Finish.
   - *Decided:* both are saved per folder, like the tiers that the user sets by hand. They survive a Start in any step and a restart of the app. The saved data gets a new format, with an upgrade that keeps what users have. Nothing about faces is added: a decision is a photo and a choice.
   - *Decided:* an included photo is never left out by what the app judges: not as blurry in Cull, not as a similar photo in Dedup, and not by its score or by People Coverage in Rank.
   - *Decided:* an included photo does NOT beat what the user set: the file type, the RAW+JPG setting and the range of dates. The page says when an included photo is outside one of them.
   - *Command line:* `run` follows both decisions, so that it selects the photos that the page selects, and its result says for each photo that it was included or removed by the user.
2. **An included photo stands for its group of similar photos.** *Decided:* Dedup keeps the included photo in place of the sharpest one. If two photos of one group are included, both are kept. *Command line:* the same.
3. **Included photos take places in the TOP N.** *Decided:* they count inside TOP N and stand at their place by score, with a mark that says that they are included. If more photos are included than TOP N, the selection has all of them and nothing else, and the page says so. With People Coverage, included photos come first, then a photo for everyone who is in none of those, then the best of the rest. *Command line:* the same.
4. **A removed photo stays removed.** **BREAKING** for the page: Start in Rank no longer restores the removed photos. Only restoring does. *Command line:* `run` leaves out the photos that were removed on the page, which it didn't know about until now.
5. **In the People view, a person's faces are ordered by the score of their photos**, if the folder was ranked. Which people come first doesn't change. *Command line:* no change; it has no People view.
6. **An export can keep the original file names.** The export panel gets a switch, and `run` an option. Without it, names start with the rank as today. *Decided:* if two exported photos would get the same name, such as `IMG_1.CR2` and `IMG_1.JPG` with a JPEG profile, or `a.jpg` and `A.JPG` where the system ignores case, the photo with the better rank keeps the name and the other one gets ` 2`, and the export's report names each photo that was renamed.
7. **Finish and People can be ordered by date.** *Decided:* two pills above the photos, "By rank" and "By date", of which one is selected. In Finish, the order only changes what is shown: ranks, Rank and the export stay. In People, it is the order of the faces in each row, and the rows stay. *Command line:* no change.
8. **The large view only acts on its photo.** *Decided:* its "Restore all" goes. The one next to the number of removed photos stays. *Command line:* no change.

**Not in this change:** including or removing several photos at once; a decision for a whole group or person; an option of `run` that includes or removes a photo; a list of all decisions of a folder; other patterns for exported names. No measurement, version, default or limit of an existing setting changes.

## Open questions

These were proposed but not confirmed. The design answers each one before the specs are written.

- **Removed in Finish, then Start in Rank.** In Finish, nothing takes the place of a removed photo. Proposed: after a Start in Rank, and after a restart, a removed photo is simply out, and the selection is full again. So only the gap is forgotten, not the removal.
- **Order of faces.** Proposed: only the faces inside a person's row change their order: best score first, with the weights as they are now, and faces of photos without a score after them in today's order. The sections for faces that are partly visible or too small stay as they are.
- **Include against the user's other decisions.** Proposed: Include and Remove exclude each other, and the later one counts. An included photo that the user marked blurry by hand is kept, and the mark stays.
- **An included photo without a score.** Rank doesn't score every photo, for example not the photos that Cull left out. Proposed: such a photo joins the selection at the next Start in Rank, and until then Rank and Finish say that the ranking is outdated, as they do after a change in Cull. Changing the selection still measures nothing.
- **The export's switch.** Proposed: a checkbox in the export panel that is off at first, and an option of `run`. Whether it is a setting that the app remembers, or a part of the export's request like the profile, is for the design.

## Capabilities

### New Capabilities

- `photo-decisions`: including and removing a photo, what each one beats and what beats it, and that both are remembered per folder and followed by the page and by `run`.

### Modified Capabilities

- `finish-step`: "Removing photos in both steps" no longer lets a Start in Rank restore the removed photos, and the large view no longer offers to restore all. "The same photos in Rank and Finish" also holds for included photos, and allows another order in Finish. New: "The order of the photos in Finish" and "The order only changes what Finish shows".
- `photo-analysis`: "Standard selection" has the included photos, in place of a blurry one's exclusion and of a group's best photo. "Reasons" gets reasons for photos that the user included or removed.
- `people-coverage`: "The user's decisions win" and "Filling the other places" put included photos first. "Size, order and repeatability" says what happens with more included photos than TOP N.
- `people-recognition`: "People view" orders a person's faces by score after a ranking, or by date.
- `photo-export`: "Exported selection and order" allows original file names, and says what happens when two names are the same.
- `command-line`: "Same settings and results as the page" covers the two decisions, and `run` gets the option for original file names.
- `app-data`: "Permanent data folder" and "Updates of the app" name the decisions as data that is kept.

## Impact

- **Saved data:** a new format in `curator/store.py` with an upgrade. `SECURITY.md` and `README.md` say what is stored and how to delete it. A branch with this change needs `PHOTOCURATOR_DATA`, or the developer's real data is upgraded.
- **Core:** `curator/decide.py` (tiers, what can be selected, the selection), `curator/dedup.py` or `curator/pipeline.py` (which photo stands for a group), `curator/coverage.py` (included photos before coverage), `curator/export.py` (names and clashes), `curator/cli.py` (reasons, the export's option).
- **Page:** `web/session.py` (the two sets of removed photos that are held in memory today), `web/steps.py` (Start in Rank no longer empties them), `web/app.py` (the routes for removing, restoring and including, and the order of faces), `web/templates/page.html`, `web/static/page.js` and `web/static/page.css` (the button in the large view, the mark on a photo, the export's switch).
- **Earlier decisions that are replaced:** "Ranking again" in `finish-step`, and "File names SHALL start with the rank" in `photo-export`. The design names the archived changes they come from.
- **No new dependency, no network use, nothing written to the photo folder.**
