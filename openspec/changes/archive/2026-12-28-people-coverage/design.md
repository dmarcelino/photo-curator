# Design

## Context

See `proposal.md` for the motivation. What shapes the approach, as of commit `fcb91c0`:

- `Analysis` in `curator/pipeline.py` measures, and `curator/decide.py` decides from saved values. The page calls `build_topn()` for every progress request, weight change and removed photo, so the selection is made often.
- Every readable photo has a score and a group of similar photos, also if it is blurry or left out.
- Cull rates the sharpest parts of a photo. That says nothing about the faces.
- `curator/people.py` groups faces. Taking out groups with only cut-off faces happens in the route `/api/people`, so `run` can't use it yet.
- Results and run records may not contain face data, and `models remove people` doesn't change run records.

## Goals / Non-Goals

**Goals:**

- One function decides, for the page and for `run`, from values only and without opening a file.
- Each step of the selection can be explained in one sentence.
- A later profile only has to switch People Coverage on.

**Non-Goals:**

- The best possible selection in a mathematical sense. See decision 4.
- Lasting identities for people, or remembering who should be left out.

## Decisions

### 1. An option of the selection, not a profile

`Settings` gets `people_coverage` (off) and `alike` (the model's default, 0.40). There is no profile format yet, because a single profile wouldn't show what the format needs. The option is called `--people-coverage`, because `--profile` already means the export profile.

*Alternative:* a "Family" profile, as in the fork plan. Rejected, because the same selection suits friends or colleagues, and the name says nothing about what it does.

### 2. Who counts as a person, and how often they appear

What `/api/people` does after grouping moves into the package, so the People view and the selection share one function. It returns the people, the partly visible faces and the small ones.

An appearance is a group of similar photos in which the person has a face, not a photo. So five photos of a burst are one appearance. A person is "in several photos" if they have at least two appearances, counted over all readable photos of the folder, also those that can't be chosen. If the user ranks without Dedup, every photo is its own group, as in the standard selection. The README says that Dedup should run first.

Every person counts, also those who appear only once. The app rather splits one person in two than merges two people, so some of them are the same person again or strangers. That costs places. Missing someone is worse, because an unnecessary photo can be seen and removed, while a missing person is easily overlooked.

### 3. Face sharpness

A new measurement, with one number for each face in the order of the saved faces. It uses the saved boxes: the face is cut out of the full-size photo, reduced to 40 pixels on its shorter side and never enlarged, and gets the same contrast-normalised measure as in `sharpness.py`. Reducing all faces to one size makes near and distant faces comparable, and matches what can be seen in an exported photo.

- The step is called `faces:<model id>:sharpness`. The prefix makes `models remove people` delete it.
- Its version contains the version of the model entry, because the numbers belong to the faces of that version.
- The limit from which a face is sharp enough is one constant. It belongs to the measure and not to the models.

The first version reduced faces to 64 pixels, with a limit of 25 from generated faces. In the owner's test (task 5.3), clearly blurred faces were still accepted, one of them far above the limit: in a dark photo, noise looks like detail. So the measure changed:

- Faces are reduced to **40 pixels**, the size of the smallest faces that are compared. This averages out more of the noise, and treats small faces like large ones.
- The outermost pixels don't count. They have no neighbours on one side, which looks like detail too, and a small picture has many of them.
- The limit is **150**.

Several measures were compared on the 693 faces of the owner's folder. 58 clearly sharp and 23 clearly blurred ones gave the limit. They come from the less sharp faces, and the coding agent judged them from close-ups, except for the photos that the owner had reported. If one sharp and one blurred face are compared, the new measure has them in the right order in 98% of the cases, and the first one in 76%. The limit was chosen with the same faces, so it can be less good for other folders.

For generated faces, without and with fine lines and noise, it gives these values, by the amount of blur (the sigma of a Gaussian blur, in % of the width of the face):

| Face | no blur | 1% | 2% | 3% | 4% | 5% | 8% | 10% |
|---|---|---|---|---|---|---|---|---|
| 40 px | 217–928 | 177–552 | 108–153 | 58–59 | 35 | 23–24 | 11–12 | 7–9 |
| 64 px | 182–799 | 152–351 | 89–105 | 49–52 | 28–30 | 19–20 | 9–10 | 7 |
| 100 px | 173–513 | 140–226 | 83–89 | 45 | 26 | 17 | 8 | 6 |
| 200 px | 186–283 | 151–170 | 88–89 | 46 | 26 | 17 | 8 | 6 |
| 400 px | 181–277 | 147–167 | 85–87 | 45 | 24–25 | 16 | 7 | 6 |
| 800 px | 179–333 | 144–179 | 84–86 | 44 | 24 | 15–16 | 7 | 5–6 |

The drawn faces without fine lines are smoother than real ones, so a slight blur already brings them below the limit.

*Alternative:* measuring the sharpness together with the faces. Rejected, because every photo that was already processed would have to go through both models again. Now it is only decoded once more, about 15 ms for a 12-megapixel JPEG in the measurements for `find-people`.

*Alternative:* the sharpness of the photo. Rejected, because a sharp background with a blurred face counts as sharp.

### 4. The selection in five steps

`curator/coverage.py` gets, for each photo, its score, its group, whether it can be in the standard selection, whether the user left it out, and which people it shows with which sharpness.

Suitable are all photos that the user didn't leave out. A manual mark "blurry", a removed photo, another file type and the other half of a RAW+JPG pair all count as left out. A photo that Cull labelled blurry is suitable, but only for coverage.

1. **Once.** Choose the photo that covers the most missing people from several photos, then the most missing people from one photo. Of equal ones, the better score wins, then the name. Repeat until nobody can be added or N is reached. For someone in several photos without a sharp face, only the photo with the least blurred one counts, and it is marked.
2. **Similar photos.** For people who are still missing because their group is already used, first try to replace the chosen photo of that group by one that shows more people. If that doesn't work and there are places, add a second photo of the group.
3. **Twice.** Like step 1, for people with one appearance who have another suitable one.
4. **Tidy up.** Drop photos that coverage doesn't need any more, and replace others by photos with a better score, as long as nobody loses an appearance that steps 1 to 3 aimed for. While someone is still missing, that is only the first appearance. If this makes room for more people, steps 1 to 4 start again.
5. **Fill.** Add photos of the standard selection one by one, with the best balanced score (decision 5) first. Only one photo per group. These photos show people too, so step 4 then looks once more at the photos that were chosen for coverage.

This ends: a round is only repeated if it covered more people, dropping makes the selection smaller, and replacing always takes a better photo.

Looking again after step 5 was added while testing: with six places, a group photo with 10 points stayed in the selection although the filled places showed the same three people in better photos.

At the end, the chosen photos are ordered by their real score. A photo is marked as chosen for coverage if it isn't in the standard selection and comes from steps 1 to 4.

If nobody was recognised, steps 1 to 4 do nothing and step 5 gives the standard selection.

*Alternative:* start with the standard selection and swap photos in for missing people. Rejected, because the result with few places depends on what happened to be there, and group photos that cover many people at once are found late.

**Less coverage than possible.** Choosing step by step can miss someone (task 2.4). 20,000 random cases with 4 to 10 photos and up to 6 places were compared with every possible selection. No selection had more than N photos or a photo that the user left out. In 101 cases (0.5%), another selection would have been better:

| Compared with the best selection | Cases |
|---|---|
| One person fewer | 75 |
| Two people fewer | 1 |
| As many people, but fewer of those who are in several photos | 24 |
| One person more, but fewer of those who are in several photos | 1 |

The cause is that each photo is chosen for what it adds at that moment, and a place is then missing for someone else. In 38 of the 101 cases, the first photo already rules out the best selection, in the others a later choice does. An example: with the photos {1,2,3,4}, {1,3,5} and {2,4,6} and two places, the first one is chosen because it shows four people, and then 5 or 6 is missing. The other two together show all six.

It only happens if places are scarce. With as many places as photos, everyone who has a suitable photo was covered in all 20,000 cases, and one more place was enough to show as many people as the best selection in all but one of the 101. In another 448 cases, the coverage is the best possible, but fewer people appear twice than could.

`tests/test_coverage.py` has the example and compares 1,500 random cases.

**Time** (task 2.5). For 1,000 photos, 60 people and N = 50, the selection takes about 0.035 seconds on a Mac with 18 cores, of which it uses one. For 3,000 photos, 150 people and N = 500 it takes about 1.5 seconds. The page keeps the last result, so this is only noticeable when something changes.

*Alternative:* an exact solver such as OR-Tools. Rejected, because it is a large dependency, and the uncertain part is who counts as a person, not the calculation. The app says "not covered", and never that it is impossible.

*Alternative:* never choose a photo for coverage if its largest face is blurred. Rejected in the owner's test (task 5.3). With selective focus, the sharp person is often not the nearest one, so the largest face can be blurred on purpose. A photo can therefore be chosen for a sharp person in the background while people in front are blurred, and someone with only blurred photos still gets the least blurred one.

### 5. `balance_appearances`

In step 5, a photo's score changes by up to 5 of 100 points. The change follows from how often the people in the photo appear in the selection so far, compared with the average of all covered people: up if they appear less often, down if more often. For several people in a photo, their average counts. A photo without people keeps its score, so balancing doesn't directly favour or disfavour landscapes and details.

It is a constant in `coverage.py`, called `BALANCE_APPEARANCES`, and always on with People Coverage. 0 switches it off. The 5 points were a starting value without evidence. In the owner's test (task 5.3), the slightly lower quality of some photos chosen for coverage was as expected, so they stay. People who are in only one photo didn't take too many places.

*Alternative:* a setting on the page. Left for later, if someone misses it.

### 6. Reasons without people

`Decision` gets no field for people. New are:

| What | How |
|---|---|
| Chosen for coverage | `selected` with the detail `so that everyone appears` |
| The same, with a blurred face | the detail also says that the face is blurred |
| Would be in the standard selection | the new reason `made room`, and `represented_by` if another photo of its group was chosen |

If a group is represented by another photo than usual, `represented_by` names the chosen one. Of two chosen photos of a group, it is the one with the better score.

`coverage.py` also returns the people who aren't covered, with one of four reasons: no place left, the only face is blurred, the user left out their photos, or their photos couldn't be read any more after the faces were found. The page gets their faces. `run` only counts them.

### 7. Rank does the extra work

With the option, Rank looks for faces and measures their sharpness after it has scored all photos. God Mode therefore needs no other step, and `run` does the same. If People ran before, the faces are already saved.

The models are loaded before the thread starts, like for People, so a missing model refuses the run. God Mode asks `/api/people/problem` before Cull if the option is on, because otherwise the user would only find out after Cull and Dedup. While Rank runs, the page shows the standard selection, and the status says that people are not taken into account yet instead of that the TOP photos are final.

Rank puts the faces into `state['people']['found']`, because `/api/face` makes its thumbnails from there.

### 8. The page

The switch is below the weights. Next to it, the page explains that it needs Dedup and people recognition, or how to install the latter. After Rank, a line above the photos says how many people are covered, followed by the faces of those who aren't. Photos chosen for coverage have a small label.

`/api/weights` also takes the switch and `alike`. Without saved faces for the folder, switching on doesn't start anything by itself: the page says to start Rank again. `build_topn()` keeps its last result, and only makes the selection again if the scores, weights, N, switch, `alike` or removed photos changed.

N now updates the page like the weights do, and keeps its value when the user changes tabs. Today, the photos on the page follow N only after a weight changes, and opening Rank or starting God Mode sets it back to 50. With People Coverage, the page would then show other people than the export has.

### 9. Tests without real people

As in `find-people`: prepared faces and a fake model, with prepared sharpness values for the selection. Small cases are compared with every possible selection, to check that steps 1 to 4 don't miss coverage that is possible there. Cases where they do are kept as a test and described here, not hidden.

## Risks / Trade-offs

- **[Places for strangers and for people who were split in two]** → People in several photos come first, very small faces don't count, and the slider and × help. The page shows how many people were counted.
- **[The limit for sharp faces doesn't fit other cameras]** → It is measured at one size and relative to contrast. The owner's test uses real photos, and the limit is one constant.
- **[Glasses, beards and make-up raise the sharpness of a face, smooth skin lowers it]** → Accepted. A face that is wrongly seen as blurred is still used if it is all there is of someone in several photos.
- **[Closed eyes and bad expressions]** Nothing here notices them. → Documented. This is part of a later change.
- **[A weak group photo pushes out better ones]** → Step 4 replaces it if the same people can be shown with better photos.
- **["Everyone is covered" sounds like a promise]** → The page adds that people the app didn't recognise can still be missing.
- **[Rank takes longer]** → Only with the option, and only the first time. Measured with `tests/benchmark.py` on 250 generated photos of 12 megapixels, on a Mac with 18 cores (task 5.2):

  | | First run | Second run |
  |---|---|---|
  | Cull, Dedup and Rank without the option | 22.2 s | 0.1 s |
  | Rank again with People Coverage | 20.8 s | 0.0 s |
  | Photos decoded for People Coverage | 500 (each twice) | 0 |
  | The selection itself | 0.016 s | 0.016 s |

  The photos have no real faces. YuNet looked for some in all of them, and each photo got two prepared faces, so the time for describing faces with SFace isn't included.

## Migration Plan

Nothing to convert. An earlier version ignores the new measurement, and `models remove people` of the earlier version deletes it as well, because of its name.
