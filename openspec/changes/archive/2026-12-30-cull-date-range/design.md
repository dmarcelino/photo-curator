# Design

## Context

See `proposal.md` for the motivation and `specs/` for the behaviour. What shapes the approach, as of commit `993aae2`:

- Every step makes its own `Analysis`, which lists the folder into `analysis.photos`. Cull, People, the scores of the photos that are left out, and the reasons of `run` all go through that dictionary.
- The steps hand each other paths through `state`. A complete Cull counts for the later steps, and a new Cull makes an older Dedup outdated.
- The page knows no photo before Cull has run. The file type filter is made from Cull's results and only applies from Dedup on, so it is no model for a range that has to be known before Cull.
- Dedup already reads the capture time (`DateTimeOriginal`), but together with its other measurements, which decode the photo.
- `measure()` saves values under the identity of a photo. For everything except RAW files, finding the identity reads the **whole file**.
- `list_images()` reads one folder without its subfolders.
- The code of the page has no automated tests.

Reading only the date took 0.1 ms for a generated JPEG of 40 megapixels (30 MB) and 0.2 ms for the RAW sample in `tests/data`, compared with 240 ms and 13 ms for measuring them for Cull. The files were already in the computer's memory, so a memory card is slower. That has not been measured. Task 1.3 measured the rest, on a Mac with 18 cores and 8 photos at a time, also from memory:

| 12 megapixels | Each | Bytes read for one photo |
|---|---|---|
| 250 JPEG files | 0.19 ms | 745 of 1.0 MB |
| 20 HEIC files | 0.37 ms | all 1.4 MB |

Measuring one of these HEIC files for Cull took 263 ms. `pillow-heif` reads a HEIC file completely, although it doesn't decode it. So from a slow card, HEIC takes about as long as copying the files, and JPEG doesn't.

## Goals / Non-Goals

**Goals:**

- One place that narrows a folder to a range, used by every step and by `run`, so that no step can forget it.
- Without a range, everything gives exactly the same results as before.

**Non-Goals:**

- Changing how Dedup uses the capture time.
- One general system for the range and the file type filter.

## Decisions

### 1. The range limits the work, and isn't a filter on the results

The user decided this. Sessions that aren't wanted cost no time. The adaptive sharpness limits also come from the chosen photos only, so a dark concert doesn't change how a sunny hike is judged.

*Alternative:* measure everything and filter afterwards, like the file type. Rejected: it keeps the old rule that every photo is measured, but saves little time.

### 2. `Analysis` narrows its photos after listing the folder

`Settings` gets the start and the end as text or `None`, so that they can be written to JSON and to the record of a run. A method of `Analysis` reads the dates, removes the photos outside the range from `photos`, and keeps their names and whether they have a date. Each step and `run()` call it before anything else. Without a range, it does nothing and reads nothing.

The folder must first be listed **completely**. `Store.photos()` compares the list with what is saved to recognise renamed photos. If it only got the photos in the range, it would take the others for deleted ones, and could give their marks to a copy.

*Alternative:* give each step a shorter list of names. Rejected, because People and the photos that are left out don't work with a list from an earlier step, and would need the same thing again.

### 3. Dates are read directly and kept in memory, not saved

A new module reads the date of a photo and remembers it for as long as the app runs, by path, size and time of change. It doesn't use `measure()`, because that would read every JPEG and HEIC on the card completely, just to be able to save a few bytes. After a restart, the dates are read again.

Several photos are read at the same time with `workers.for_each()`, which also gives the progress and a way to stop.

*Alternative:* save dates in the database by name, size and time of change. It needs a new version of the database, and is only worth it if reading from a card turns out to be slow. Task 1.3 measures that.

### 4. Where the date comes from

`DateTimeOriginal`, as in Dedup, with the same helper for both. For RAW files, it comes from the embedded preview. If that has none, the time that LibRaw reports is used, if the installed `rawpy` offers it. A RAW file is never developed for its date. TIFF files are opened without reading them completely, because only their EXIF is needed.

The time is compared as the camera wrote it. Converting it to seconds, as Dedup does, depends on the time zone of the computer and could put a photo on the other side of a limit. What isn't a valid date counts as no date.

*Alternative:* the date of the file for photos without one. Rejected: copying can change it, so photos could silently land in the wrong session. Dedup avoids it for the same reason.

### 5. Sessions with a gap of more than two hours

The user has a lunch and a dinner on the same day, with different guests. So stops for whole days are not enough.

| Stops | Lunch and dinner | Party past midnight | Problem |
|---|---|---|---|
| Days | one stop | two stops | can't separate the user's own example |
| Hours with photos | separate | several stops | a trip of two weeks can have over a hundred stops |
| **Sessions** | separate | one stop | the gap is a guess |

A scale that is true to time was rejected too: with sessions months apart, one of three hours would be too thin to grab.

Two hours is an estimate. It is one constant, and the exact times are there for when it is wrong. Task 5.2 checks it with real cards.

### 6. An open end is not the same as the time of the first or last photo

The page sends a start only if it leaves out a photo with a date, and the same for the end. So the full range is sent as no range. Photos without a date are then included, and so are photos that were added since the dates were read. As soon as one end is sent, photos without a date are out.

In `run`, giving `--from` or `--to` always counts as a range.

Both ends include their whole minute, because the fields show no seconds.

### 7. Which range a step uses

```
Step starts
  |
  +-- Cull ---------------------------> selected range
  |
  +-- Dedup, Rank, People
        |
        +-- complete Cull here? ------> range of that Cull
        |
        +-- Rank on a valid Dedup? ---> range of that Dedup
        |
        +-- otherwise ----------------> selected range
```

The app decides this and not the page, because it knows which results are complete. Each step remembers its range in `state` and reports it with its progress. The page compares it with the selected one and shows the note if they differ.

People also follows it, although it uses nothing else from Cull. Rank with People Coverage hands its faces to People, so with different ranges, the People view would depend on which of the two ran last.

*Alternative:* always use the selected range. Rejected: after widening it, photos that Cull never saw would get into the TOP N, or silently be missing.

### 8. The local API

- One address starts reading the dates of a folder, and another one reports the progress and then the sessions (first and last time, number of photos) and the number without a date. It refuses the same folders as the steps do.
- The answer names its folder, and the page ignores it if another one was chosen meanwhile. A new folder stops reading the last one.
- The path field changes with each key, so the page waits for a short pause before it asks.
- If the answer names another folder, because a second tab asked for it, the page asks again after a second. The dates that were read are remembered, so both tabs get theirs.
- Starting a step gets two more values, `start` and `end`. The app checks them again, unless the step uses the range of an earlier one: the user may be typing while God Mode runs.
- One more address tells the page, for each step after Cull, the range of its results and the range it would use now, with the step that one is from. Without it, the page couldn't say before a start, or after it was reloaded, which dates apply.
- The page counts the photos in the range itself while a handle moves. So the answer also has the times of the photos, without their names.

### 9. The slider

Two range inputs of the browser lie on top of each other, shifted by the width of a handle. At the same session, the handles are then next to each other, and both can still be moved. They are the browser's own controls, so the keyboard and screen readers work without own code for them. Each has a label, and `aria-valuetext` with the date and time. Small bars above show how many photos each session has. Below are two `datetime-local` fields.

If a typed time lies within a session, the handle stands at that session, and the field shows the typed time. Moving the handle replaces it. While a part of a date is missing, the browser reports an empty field. The page then keeps the last date, says that it is not complete, and starts nothing. Only a field that is completely empty is an open end.

With one session, there are only the fields. The range is kept in a variable on the page, for the chosen folder.

The other steps show the range as text, because it is only changed in Cull.

### 10. The reason in `run`

Photos outside the range get the reason `other date`, next to `other type`. The detail says if the photo has no date. They are not counted as unreadable, so they don't change the exit code.

A photo that can't be opened, for example because of an error of the memory card, may well be in the range. So it is not left out as one without a date: it counts as unreadable, with the exit code 3 and in the message of each step, and is tried again the next time. A damaged photo that can be opened counts as one without a date.

## Risks / Trade-offs

- [Reading dates from a slow card takes long] → It runs in the background with its progress, and any step can be started meanwhile with the full range. Decision 3 names what to do if it is too slow.
- [The camera had the wrong time, or two cameras differ] → The app can't know. The user sees the times and can type others. `README.md` says so.
- [A card has its sessions in several folders, such as `100CANON` and `101CANON`] → The slider covers only the chosen folder, as all steps do. `README.md` says so.
- [The user forgets that the range is narrowed] → Cull shows "412 of 1630 photos", the other steps show the range, and another folder starts with the full one.
- [A person who was ignored with the range of the lunch counts again with the full range] → This follows the existing rule that all faces in a row have to be ignored, and the row says how many are.
- [The same folder now has different tiers for different ranges, because the limits adapt] → That is intended. Tiers set by hand always win.
- [The code of the page has no automated tests] → The rules are in the app, where they are tested. Each task for the page names what to check in the browser, with generated photos.

## Migration Plan

Nothing to migrate: the database stays as it is, and an earlier version can use it.
