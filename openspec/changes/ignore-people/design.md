# Design

## Context

See `proposal.md` for the motivation. What shapes the approach, as of commit `ce94c63`:

- **There are no lasting people.** `people.everyone()` groups the faces again each time, from the saved faces and the slider value. The number of a person changes with both. Only a face can be recognised again: by its photo, the model entry with its version, and its position in the list of faces that this version found.
- `with_everyone()` in `curator/pipeline.py` groups the faces and calls `coverage.choose()`, for the page and for `run`. The page keeps the last result and compares what it was made from.
- The page has the faces in memory, in `state['people']['found']` and `state['rank']['people']`. These can belong to different folders.
- Tiers set by hand are rows in `mark` that belong to a photo in a folder. They follow a renamed photo and go when it is replaced.
- Measurements belong to the content of a photo, so copies in other folders share them.
- The saved data has format 1. A version of the app refuses data with a newer format and leaves it unchanged.

## Goals / Non-Goals

**Goals:**

- One rule decides who is ignored, for the People view, the page's selection and `run`.
- Someone who matters never disappears from coverage without the user having seen their face among those they ignored.
- The five steps of the selection stay as they are.

**Non-Goals:**

- Lasting identities for people.
- Keeping what is ignored when another model is used.

## Decisions

### 1. Faces are ignored, and a person only if all their faces are

Ignoring a person marks every face in their row. A person is ignored if all faces of their group are marked. A small function in `people.py` divides the people into those who count and those who are ignored. It runs after the grouping and doesn't change it.

If a row splits, all parts stay ignored. If an unmarked face joins, the person counts again, and one click ignores them again. The row says "4 of 5 faces ignored", so that this is no mystery.

*Alternative:* one marked face is enough, or more than half. Rejected. If a looser setting joins a stranger with a relative, the relative would silently get no places. A person who counts by mistake can be seen, and a missing one is easily overlooked. This is the same choice as in `people-coverage`, decision 2.

*Alternative:* take the marked faces out before the grouping. Rejected, because it changes the averages that decide which other faces belong together, and an unmarked face of a stranger would still count.

### 2. Saved in a table of its own

Format 2 adds the table `ignored_face`, with one row for each marked face: the photo (a reference to `photo` that is deleted with it), the step and the version of the model entry, and the number of the face.

- Because it refers to the photo row, it applies only to that folder, follows a renamed photo and goes when the photo is replaced or edited, like the tiers.
- With the step and version, a mark never applies to a face that another model found. The marks of the first model are used again if the app goes back to it.

`Store` gets a method that returns `{file name: numbers}` for a folder and entry, and one that sets or deletes the marks of several faces in one transaction. So a row is never half ignored because of an error.

*Alternative:* another measurement with the step `faces:<model id>:ignored`, which needs no new format. Rejected, because it is a decision of the user and not a measurement, and copies of a photo in other folders would be ignored too.

*Alternative:* save where the face is instead of its number, to find it again with another model. Rejected for now, because no other model is planned, and a wrong match would ignore somebody else.

### 3. Deleted with the face data

A mark says that somebody is in a photo and doesn't matter to the user, so it is face data. `models remove people` deletes the marks in the same way as the other face data: in one step with it, before the file is written anew, so that no trace is left. This works for every entry, by the same prefix of the step. If there are only marks, the command still says that it deleted face data.

### 4. The selection doesn't know about ignored people

`with_everyone()` gets the marks, and gives `choose()` only the people who count. So ignored people have no first or second appearance, no label for a blurred face and no effect on `BALANCE_APPEARANCES`. A photo that shows only them is treated like one without people and keeps its score.

`with_everyone()` returns the people who count, because the page finds the faces of those who aren't covered by their position in that list, and separately the ignored ones, whose faces it shows too. `Coverage` gets the number `ignored`, with 0 as default. `Coverage.people` stays the number of those who count.

If everybody is ignored, nobody is left for `cover()`, which already returns the standard selection then. The page and `run` look at `ignored` to say why.

*Alternative:* a flag for each person in `coverage.py`. Rejected, because every step would have to check it.

### 5. What `run` reports

The JSON document has `found`, `covered`, `not_covered` and the new `ignored`, and `found` is the sum of the other three. So `found` keeps its meaning: how many people were recognised. The message mentions ignored people only if there are some.

`run` reads the marks when it makes the selection. There is no option to switch this off, like for the tiers set by hand.

### 6. The local API

`POST /api/people/ignore` gets a list of faces, each with the path of its photo and its number, and whether they are ignored. The page sends the faces of the row that the user saw. A person's number would be wrong if the slider moved in the meantime.

The server accepts only faces that it has in `state['people']['found']`, and refuses the whole request otherwise. After saving, it reads the marks of the folder again for the People view, and for Rank if that has the same folder. The marks are part of what the page's last selection was made from, so it is made again only when they change. Both are also read at the end of a People or Rank run.

`/api/people` returns the ignored people in a list of their own, and for each face its number and whether it is ignored. If saving fails, the route returns the message of the `StoreError`, like the route for tiers.

### 7. The page

- Each row has an "Ignore" button below "Show all", and each face in "In one photo" has one below it. It is always visible, because a touch screen has no hovering. A face is a button already and can't contain another one, so the two get a common parent.
- After a click, the row or face stays in its place, dimmed, and its button says "Undo". It moves to the section "Ignored" when the view is loaded again, by the slider, another run or a change of tabs. If it moved at once, the next face would slide under the pointer and could be ignored by mistake. The keyboard focus stays on the button too. The number of people changes at once.
- "Ignored" comes after "In one photo" and before "Only partly visible", which are faces and not people. It has rows and single faces like the sections above it.
- Whether something is ignored is also said in words, not only by dimming, and the button's label for screen readers names the person.
- No confirmation, because undoing is one click.
- Going back to Rank already makes the selection again, because of the slider. Below what it says about coverage, it says how many people are ignored. Their faces are next to those of the people who are not covered, dimmed and with the label "Ignored", so they need no heading or row of their own. If there are many faces, they scroll. So someone who was ignored by mistake is noticed there too. This was added after the first trial. Undoing stays in People. The help of the switch says that people can be ignored in People.

### 8. Tests without real people

As before: prepared faces, a fake model and generated photos.

## Risks / Trade-offs

- **[An earlier version of the app refuses the data after the upgrade]** This also concerns other copies of the app on the same computer. → It says that a newer version is needed and changes nothing. See the Migration Plan.
- **[An ignored person counts again after new photos were added]** → Intended. The row says why, and one click ignores them again.
- **[People ignored after a stopped People run]** The rest of their faces is not known yet, so they can count again after the next run. → Same as above.
- **[A person who was recognised as two is ignored only in one row]** The other row still counts. → The README says to ignore both rows, or to move the slider first.
- **[Many strangers need many clicks]** → Accepted. The owner tried it on a folder of their own and decided that one click for each person is enough. Faces stay in their place, so the clicks are quick. Selecting several could still be added without another format.
- **[Someone is ignored by mistake]** → They are in the section "Ignored" with an undo, and Rank shows their faces.

## Migration Plan

The upgrade to format 2 only adds an empty table. Tiers, measurements and run records stay as they are.

An earlier version can't use the upgraded data. To go back, let the earlier version use another data folder with `PHOTOCURATOR_DATA`, or a copy of the data folder that was made before the upgrade.
