# Design

## Context

See `proposal.md` for the motivation. What shapes the approach, as of commit `207a786`:

- `_Chosen` in `curator/coverage.py` has "once, twice, thrice" written into its steps: `appearances()` returns three sets, `_twice()` is step 3, `_needs()` decides with them which photos are still needed, and `cover()` compares the first two to know when to stop.
- `SETTINGS` in `curator/pipeline.py` gives the page, the server and the command line their limits, before any photo is opened. `people_coverage` is a `switch` there.
- The page asks for the selection while the slider moves, at most every 140 ms, and `with_people()` in `web/session.py` keeps the last result until something in `made_from` changes. The switch is not in `made_from`, because without it there is nothing to keep.
- `Coverage.without()` takes the photos away that were removed in Finish. It knows whom each photo shows, but not which photos are similar.

Replaced are parts of two decisions of `people-coverage` (archived as `2026-12-28-people-coverage`): of decision 1, that the setting is a switch, and of decision 4, that step 3 stops at two appearances. The rest of both holds.

## Goals / Non-Goals

**Goals:**

- With 2, exactly the selection of today.
- One rule for every number, and no special case for a high one.

**Non-Goals:**

- A better search. Choosing step by step can still miss someone when places are scarce, as the earlier design explains.
- Protecting places for the best scores. See decision 2.

## Decisions

### 1. The same setting with another kind

`people_coverage` keeps its name in `Settings`, in requests and in results, and becomes a `whole` number with the limits 0 to 10 and the default 0. The checks, the messages and the limits of the slider then follow from the table. 0 is false for Python and JavaScript, so every `if settings.people_coverage` still asks the right question.

`true` is refused, like for TOP N. Taking it as 2 would be a second way to say the same, for a client that doesn't exist.

*Alternative:* the switch stays, with a number next to it. Rejected, because 0 and "off" would be two ways to say the same, and the number would have no meaning while the switch is off.

### 2. Fixed limits

The maximum is 10, whatever TOP N is and however many people were found.

*Alternative:* TOP N divided by the number of people, which was the first idea. Rejected for three reasons:

- It assumes one person in each photo. In 20 random cases each, with 400 photos of 1 to 5 people and TOP N 50, the present code shows everyone twice with 30, 40 and 60 people, where the division gives 1, 1 and 0. With 60 people, People Coverage couldn't be switched on at all.
- It changes with TOP N, with how alike faces must be, with ignored people and with the folder, so a value that the user chose would change by itself.
- `run` checks its options before it knows any face, and each setting has one set of limits for the page and the command line.

A number that is too high isn't harmful for coverage, because a further appearance only gets places that the one before left. What it costs is places for the best scores. The user sees that in the photos, and the line above them says what was reached.

### 3. The steps for any number

With `each` as the number that the user chose:

- `appearances()` returns a list: who appears at least once, twice, and so on up to `each` + 1 times.
- Step 3 goes from the second appearance to the last. For each, it adds photos for those who have exactly one fewer, until none can be added. As now, it does nothing while someone is missing who could be covered.
- `_needs()`: someone needs a photo that shows them unless they appear more than `each` times. While someone is missing, or for a second photo of a group, it is once, as now.
- `cover()` compares how many people reach each appearance, in this order, to know whether another round helped. It still ends, because a round is only repeated if that got better.
- From 3 on, `cover()` makes a second selection, in which nobody needs a further appearance while someone who could have the one before lacks it. The better of the two counts, compared like the rounds: who appears once, then twice, and so on. If they are equal, it is the first one, and if nothing can be better than the first one, the second one isn't made.

The second selection was added after the review. A photo that is kept for a third appearance can take the place, or stand for the group of similar photos, that somebody else needs for a second one, also if there are enough places. The second selection alone avoids that, but was worse than the first one in 451 of 2,500 random cases with 10, because photos for later appearances are dropped too.

With 2, these are the same sets and comparisons as today, so the existing tests of `tests/test_coverage.py` pass unchanged apart from the new argument. A new test compares with selections that were made by the code before the change.

With 1, step 3 does nothing, and tidying up drops every photo that is only a second appearance.

*Alternative:* one pass that always helps whoever appears least. Rejected, because it would give other selections for 2.

### 4. What was reached

`Coverage` gets `reached`: how many people appear at least `each` times. It counts appearances like the steps do: similar photos once, and only photos that were good enough to be chosen for that person. For that, `Coverage` also keeps the group of each selected photo, so that `without()` counts again after a removal in Finish.

The page gets `reached` and the number that it is for, in `coverage` of the ranking. The line above the photos:

| Case | Text |
|---|---|
| Everyone, as often as chosen | Everyone who was recognised appears at least 3 times: 12 people. |
| Everyone, some less often | Everyone who was recognised appears: 12 people. 9 of them at least 3 times. |
| Someone is missing | 10 of 12 people appear, 7 of them at least 3 times. |

With 2 it says "twice", and with 1 nothing is added. Ignored people are mentioned as now.

`run` gets `reached` in `people` of its JSON document, next to `covered`, and in its message. It is there for every number, and with 1 it is the same as `covered`.

*Alternative:* a list of the faces that appear less often. Left out, because they are not missing, and the list would be long with a high number.

### 5. The command line

`--people-coverage` takes an optional number (`nargs='?'`), and without one it means 2, so most scripts go on working with the same selection. The price is that a folder directly after the option is read as the number. That stops with a message and doesn't run with something else. The README puts the folder first, and the help says so.

*Alternative:* always ask for the number. Rejected, because it breaks every script instead of few.

*Alternative:* a second option for the number. Rejected, because the page has one control, and `--people-coverage` with 0 in the other option would contradict itself.

### 6. The slider

It replaces the checkbox at the same place and keeps the id `peopleCoverage`. Its label is "Photos of each person", with the number, or "off" at 0. The text below it names People Coverage, because the README and the tabs use that name. The value is read as a number: the text `"0"` would count as switched on.

People recognition is only checked when the slider leaves 0 or returns to it, and not for every step in between, so that the box for the installation doesn't flicker.

### 7. The reasons stay

A photo that was chosen for a second or third appearance keeps the detail "so that everyone appears" and the label "For coverage", as a photo for the second appearance does today. Another text for each appearance would be new detail in the result of `run` about how often someone is in the photos, without a use.

## Risks / Trade-offs

- **[The selection takes longer with a high number]** Steps 3 and 4 run for more photos. Measured with generated photos on an Apple computer: 1,000 photos with 60 people and N = 50 take 0.01 seconds with 2 and 0.03 with 10; 3,000 photos with 150 people and N = 500 take 0.4 and 0.8 seconds. That was with one selection. With the second one of decision 3, the first case takes 0.06 seconds with 10, and the large one about 1. The slowest that was measured, 3,000 photos with 400 people and N = 500, takes 1.2 seconds with 2 and 2.1 with 10. → Below the limit of 3 seconds, so nothing was made faster.
- **[`with_people()` keeps the selection of another number]** because the number is not in `made_from`. → It goes in, and a test changes only the number.
- **[With a high number, weak photos push out the best ones]** → It is what the user asked for. The slider shows the result at once, and step 4 still takes the best photo that shows the same people.
- **[With a higher number, someone can lose their second photo]**, as decision 3 explains. → With both selections, it was one person fewer in 2 of 2,500 random cases with many similar photos, each with 3, 5 and 10. With only the first one, it was so in 25 to 27. Nobody was missing because of it. What is left is a limit of choosing step by step, and the README says so.
- **[Someone who was split in two gets twice the photos]** → As today, but with more places. The README says how to join them or ignore one.
- **["At least 3 times" counts fewer than the user sees]**, because similar photos count once and blurred faces don't. → The README says so.
