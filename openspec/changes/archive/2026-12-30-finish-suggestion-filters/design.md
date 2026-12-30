# Design

## Context

See `proposal.md` for the motivation. What shapes the approach, as of commit `ffd23c5`:

- Everything is on the page in `photo_curator.py`. The app sends each photo of the TOP N with `crops`, `cropped` and `brighter`, and the labels follow from those (`CROP_LABEL`, `LIGHT_LABEL`).
- `#filterBar` is already above the photos. `setupFilterBar()` fills it for Cull and hides it in every other step. In Cull, one chip of each group is on.
- `renderRanking()` keeps the TOP N in `ranked`, and `renderRank()` puts the same list into `photos`. The gallery, the large view and the answers after accepting something all read `photos`, and a card knows its photo by its place in that list.
- While Finish looks for improvements, the gallery is drawn again about three times a second.
- The tests cover the app's answers, but not the code of the page. That has been checked in a browser so far.

## Goals / Non-Goals

**Goals:**

- One place that decides whether a photo has an open suggestion, used by the labels, the numbers and the filters, so that they can't disagree.
- With no filter on, everything works exactly as before.

**Non-Goals:**

- One general system of filters for Cull and Finish. They share the bar and the look of the chips, and nothing else.

## Decisions

### 1. The filters follow the labels

A pill shows the photos with the label of the same name. So "Crop suggested" leaves out photos that are already cropped, and "Dark faces" leaves out those that are brightened or kept as they are. The gallery then has what is still to be decided.

**Review** without a filter still goes through accepted photos too, as now.

*Alternative:* also show photos with an accepted version. Rejected, because the gallery would have photos with the label "Cropped" under a filter named "Crop suggested".

### 2. The shown photos are a list of their own

`photos` stays the whole TOP N, and a new list has the photos that the filters show, as `cullView` does in Cull. The gallery and clicks on it use the new list. Everything that looks up a photo by its path, such as after accepting a crop, uses `photos`.

This matters for the large view: after a crop is accepted, its photo is no longer in the filtered list. If the page looked there, it would find nothing and go on showing the crop as not used.

*Alternative:* put the filtered photos into `photos`. It needs fewer changes, but has exactly this error.

*Alternative:* hide cards with CSS. Rejected, because the arrows in the large view would still go through hidden photos.

### 3. The large view keeps the photos it was opened with

As now, it takes a copy of the list when it opens. After removing or restoring a photo, it takes the photos that match the filters and those it has had since it was opened, much like the review today. So a photo that was decided, removed and restored comes back, too.

With a filter, photos can be added to this list while the app looks for improvements, also in front of the open one. So after removing or restoring, the large view looks for the photo itself and not for its place: it shows the photo that was just removed if it is back, or else the same one, or the next one that is left.

**Review** is only there if one of the shown photos has something to review.

### 4. Which improvement a photo opens with

If only one pill is on, its kind comes first for photos with both. The review still asks about both kinds before it goes on to the next photo, as `brightness-suggestions` requires, but in this order.

*Alternative:* only ask about the kind of the filter. Rejected for now: it is quicker, but the review would then follow two different rules.

### 5. The pills

- They are the chips from Cull, but each one is a switch, so they get `aria-pressed`. Pressing one only changes its state and doesn't build the bar again, so that the keyboard keeps its place.
- Both are there whenever Finish shows a TOP N, also if no improvement is switched on, so the bar doesn't jump while suggestions are found. They also stay if the user removed all photos, because restoring them brings the TOP N back.
- They have no numbers. The line below already says how many photos have a suggestion.
- If a filter shows nothing, the gallery says that no photo here has this label, and that switching the filter off shows all of them. If the user removed all photos, the message for that comes first.

### 6. Reset with a new ranking

The filters are kept in a variable on the page, like those of Cull. They are switched off where the page forgets the ranking because Cull, Dedup or Rank starts. God Mode starts with Cull, so it needs nothing of its own. If the app refuses to start a step, the ranking stays, and so do the filters.

*Alternative:* switch them off with every change of the step. Rejected, because going to Rank and back to check something would lose them.

## Risks / Trade-offs

- [The user exports with a filter on, and expects only the photos that are shown] → The button says how many photos are exported, the sidebar says "12 of 50", and `README.md` says it too.
- [The user forgets that a filter is on and misses photos] → The pill is highlighted right above the photos, and a new ranking starts without filters.
- [The code of the page has no automated tests] → Each task names what to check in the browser, with generated photos, and task 1.1 first checks that nothing changes without a filter.
