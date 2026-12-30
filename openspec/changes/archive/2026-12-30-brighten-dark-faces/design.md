# Design

## Context

See `proposal.md` for the motivation. **This change builds on `add-finish-step` and `include-small-models`**, as of commit `fc4ec84`. Archive `include-small-models` first: both change the same requirement of `command-line`.

What shapes the approach:

- Finish has a search of its own for improvements, and one object in the ranking for what was found.
- `faces.FINDER` finds faces with a model that is part of the app, and uses the faces that People already found. Crops use it.
- The saved faces have their box as fractions of the upright photo. How sharp each face is, is a separate measurement of the same faces.
- `export.convert()` makes a photo upright, cuts out an accepted crop, converts to sRGB and reduces the size. `write_preview()` does the same for the comparison on the page.
- Accepted crops are rows that belong to a photo in a folder. They follow a renamed photo and go when it is replaced.
- The saved data has format 3.

### What was tested before

On a folder of the owner with 424 photos, 355 of them with faces of at least 40 pixels. Lightness is L* from CIELAB, from 0 to 100, measured after the conversion to sRGB. All pictures were 2048 pixels long.

General improvements were ruled out first: the contrast range of these photos has a median of 100 of 100, so automatic contrast would change almost nothing.

The test took all 10 photos of the TOP 50 in which the main faces were at least 20 darker than the rest of the photo, or at least 10 darker than the same people usually are. The owner compared each with its corrected version without knowing which was which. The rule set before was: at least 7 of 10 preferred, and none unnatural.

| Lightness of the main faces | Photos | Corrected one preferred | Original preferred | No difference |
|---|---|---|---|---|
| 12 to 24 | 7 | 7 | 0 | 0 |
| 35 to 57 | 3 | 0 | 1 | 2 |

None of the 10 looked unnatural. So the test was passed exactly, and the limit for the lightness was found afterwards. It comes from one folder and one person.

Calculated afterwards with the same values:

- Comparing with the rest of the photo finds all 7. For them, comparing with the same person in other photos adds nothing, and gives the same strength.
- With the limit at 30, the rule finds 7 photos in the TOP 50, and 81 in the whole folder. At 25, it finds the same 7, and 62.

### The second comparison (task 5.3)

On 2026-12-29, the owner compared 10 more photos in the same way, with the rule set before: at least 7 of 10 preferred, and none unnatural. They were the best-scored photos with a suggestion, one of each group of similar photos. **It was not passed.**

| Lightness of the main faces | Photos | Brighter one preferred | Original preferred | No difference |
|---|---|---|---|---|
| under 24 | 6 | 3 | 1 | 2 |
| 24 to 30 | 4 | 3 | 1 | 0 |

None looked unnatural. The plan asked for another folder, but the photos came from the same one, without the 10 of the first test. So this says nothing about other people and places.

The owner's impression was that it works if the photo also has something very bright, and that it otherwise doesn't help, partly because noise becomes visible. Noise was not measured. The brightest parts were, for the 17 photos of both tests that the rule suggests, as the lightness that 2% of the photo exceeds:

| Lightness of the brightest parts | Photos | Brighter one preferred | Original preferred | No difference |
|---|---|---|---|---|
| 70 or more | 11 | 10 | 0 | 1 |
| under 70 | 6 | 3 | 2 | 1 |

The limit of 70 was found after the answers were known, on few photos. So it became a third condition of the rule, and task 5.5 tests it with photos that the owner hasn't judged. For the folder of these tests, 56 photos have a suggestion instead of 81.

### The third comparison (task 5.5)

On 2026-12-29, the owner compared 10 more photos from the same folder, chosen with the third condition, with the same rule. **It was not passed.**

| Lightness of the main faces | Photos | Brighter one preferred | Original preferred | Not answered |
|---|---|---|---|---|
| under 24 | 7 | 3 | 3 | 1 |
| 24 to 30 | 3 | 1 | 2 | 0 |

For the photo without an answer, the brighter version was marked as unnatural. So the test is not passed, whatever the answer would have been.

The third condition did not hold: of the photos with something bright, the brighter version was preferred for 10 of 11 in the first two comparisons, and for 4 of 10 in this one. In all three together, it was preferred for 17 of the 27 photos that the rule suggested at the time. The values that the app measures don't tell well enough which photos get better.

### What the three comparisons say together

A suggestion is only shown for the TOP N. To find photos that the owner hadn't judged, each comparison went further down the ranking. These are the 27 photos, by their position:

| Position in the ranking | Photos | Brighter one preferred |
|---|---|---|
| in the TOP 50 | 7 | 7 |
| 51 to 99 | 10 | 6 |
| 100 to 157 | 10 | 4 |

This is no proof: they are few photos from one folder, and the limit of 30 was found with the first 7. **Other events are untested.** But the third condition would have removed 2 of the 7 in the TOP 50.

The rule of 7 out of 10 was made for a correction that has to be right by itself. This one is only a suggestion, like the crops. One that doesn't fit costs a glance, and a missing one costs a better photo. So the owner decided to keep the feature, without the third condition, and with more choice:

- Suggest generously (decision 1), and offer two strengths (decision 2).
- Make both easy to compare, and remember a "no" (decision 6).

Other apps and studies fit this:

- [Google Photos](https://blog.google/products-and-platforms/products/photos/new-helpful-editor/) suggests, and the user adjusts. [DxO PhotoLab](https://userguides.dxo.com/en/photolab/the-customize-tab) finds faces against the light, starts with "Slight" and has other strengths. None of the sources that were read has an exact rule for when to brighten.
- In a study with 12 people ([Yuan and Sun, 2012](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/11/AutoExposure_ECCV2012.pdf)), automatic correction was preferred to the photo as it was for 92% of the badly exposed photos. For the others, tastes differed more. Some people mentioned noise, or wanted to adjust the result.
- In a study with 14 people ([Kang and others, 2010](https://www.microsoft.com/en-us/research/wp-content/uploads/2016/12/PersonalizedEnhancement-CVPR2010.pdf)), corrections that were trained on the taste of each person were preferred to the photo as it was in 59% of the cases.

## Goals / Non-Goals

**Goals:**

- The same correction that was tested, in the comparison and in the export, whatever the size.
- One function decides about suggestions, for the page and for `run`. It works on values only and opens no file.

**Non-Goals:**

- The best possible exposure. The aim is that faces are easier to see.
- Judging light by a person's skin. The app doesn't know why a face is dark, only how it compares with the photo.
- A general system for improvements. What crops and brighter versions have in common is shared where it is the same code, and nothing is prepared for a third one.

## Decisions

### 1. Which photos

The main faces are chosen as for crops: at least 40 pixels, and at least half as tall as the largest. They don't have to be far away, so that part of `crops.main_people()` becomes a function of its own.

- **Lightness of a face:** the median of the middle of its box: 20% to 80% of the width and 25% to 85% of the height. That leaves out hair and background.
- **Rest of the photo:** the median of everything outside all faces, also the small ones. Around each face, 20% of its width on both sides, 30% of its height above and 20% below are left out too.

A photo gets a suggestion if the median of its main faces is under 30, and at least 20 lower than the rest of the photo. 30 is in the middle between the darkest faces for which the correction didn't help and the lightest for which it did. No face between 24 and 35 was tested at first. In the second comparison, those from 24 to 30 did as well as darker ones, so the limit of 30 stays.

*Alternative:* also require something bright in the photo, as in the third comparison. Rejected, because it removed good suggestions and didn't predict better.

*Alternative:* only a limit for the lightness. Rejected: it would suggest a brighter version for people with dark skin in good light, and for photos that are meant to be dark.

*Alternative:* also compare with the same person in other photos, as in the test. Rejected, because it added nothing for the photos that mattered. Suggestions would also depend on the other photos in the folder and on the slider in People.

Someone with dark skin in front of a light wall can still get a suggestion. It is only a suggestion, and decision 2 has no target that would make everyone equally light. This limit is documented.

### 2. How much brighter

With `face` and `rest` as the two lightness values, and `Y(L)` as the luminance that belongs to a lightness:

```
wanted = face + 0.6 * (rest - face - 10)
stops  = min(1, log2(Y(wanted) / Y(face)))
```

So a face that is 20 darker gets 6 lighter at most, and one stop is always the limit. In the test, that gave 0.6 to 1 stop, and faces became 6 to 9 lighter.

This is "Brighter", the version that was compared. "A little brighter" has half as many stops, and the same limits for dark and light. Half is a starting value: nobody has compared it yet. It should also make noise less visible, but that was not measured.

*Alternative:* a slider. Rejected for now: three choices are quick to compare, and they show whether anybody needs more.

### 3. The correction

It works on linear light, with the same factor for red, green and blue of a pixel, so hues stay the same unless a colour reaches its maximum.

1. `y` is the base-2 logarithm of the luminance of each pixel, at least `log2(0.0001)`.
2. `base` is `y`, smoothed with a guided filter that follows edges. Its radius is 1/60 of the longest side, and its limit for edges (epsilon) is 0.1.
3. `t = (base - dark) / (light - dark)`, limited to 0 to 1, with `dark = log2(Y(face)) + 0.3` and `light = log2(Y(85))`.
4. The pixel gets `stops * (1 - t² * (3 - 2t))` stops brighter.

So everything as dark as the faces gets the full amount, everything from a lightness of 85 on nothing, and what is in between something in between. Because the smoothing follows edges, there are no halos. The curve always rises, so nothing darker overtakes something lighter.

*Alternative:* brighten only the faces. Rejected, because they would look lit by a lamp of their own.

*Alternative:* brighten the whole photo evenly. Rejected, because the window behind the people would lose its detail.

### 4. The same result in every size

The filter is calculated on a copy of the whole photo with 1024 pixels on its longest side. That gives two numbers for each place, `a` and `b`, which are enlarged to the size that is needed. Then `base = a * y + b` for each pixel of the photo. It is done in strips of rows, so that a large photo doesn't need several copies in memory.

The copy is always of the whole photo, also with a crop. So a crop looks like that part of the whole photo, and the preview like the export.

For the 7 photos, this differed from the tested version by less than 0.3 of 100 in lightness for 99% of the pixels.

The implementation takes 0.5 s for a generated photo of 40 megapixels, and about 50 MB on top of the photo itself. With four at the same time, in four processes or four threads, each takes 0.51 s, and with eight threads 0.6 s. Measured on a Mac with 18 cores.

`tests/benchmark.py` on the same Mac, with 250 generated photos of 12 megapixels, each with one prepared face:

| | First run | Second run |
|---|---|---|
| Measuring the lightness, with the faces already found by the search for crops | 2.9 s, 250 photos opened | 0.0 s, none opened |

Without the search for crops before it, the first run also has to look for faces. An export of 50 of these photos with WhatsApp HD takes 1.5 s, and 3.0 s if every one of them has a brighter version.

Two things to avoid: for float values, a matrix product with `@` over a whole photo was extremely slow when several processes ran at the same time, because each started its own threads. `cv2.transform()` doesn't have this problem. And converting 8 bits to linear light needs only a table of 256 values.

### 5. What is saved

- **Measurement:** the step `faces:found:<model id>:lightness`, with the lightness of each face and of the rest of the photo. Its version includes the one of the faces, as for their sharpness. Its name begins like the other face data, so `models remove people` deletes it, and like the faces that were found for crops, so `models remove crops` does too. It is made from a copy of 1600 pixels, with the colour conversion of an export.
- **Choices:** format 4 adds the table `brighter`, with one row per photo that is deleted with it: `stops`, `dark` and `light` from decision 3. If the user keeps the photo as it is, the row has no numbers. So every choice replaces the one before, and nothing is left of an undone version. With these three numbers, an accepted version stays the same if the rule or the limits change later. If the correction itself is ever changed, the old one has to stay for them. A comment at the function says so. `dark` follows from the lightness of the main faces, so it says about how light they are. It can't be left out, because the correction needs it. `SECURITY.md` says so, and how to delete it: keep the photo as it is, and then delete the face data.

Photos that OpenCV doesn't read upright get no suggestion, for the same reason as with crops: the faces would be in another place than in the export.

### 6. The page

- Finish gets the switch "Suggest brighter faces" below the one for crops. One search looks for everything that is switched on. Faces are looked for only once.
- Cards have the label "Dark faces" or "Brightened", next to the one for crops, and the thumbnail shows what was accepted. "Dark faces" says what the app found, and not that the brighter version is better. It goes away when the user keeps the photo as it is.
- The line above the photos has the numbers for crops and for brighter versions. "Review" goes through all photos with any improvement, but not to the brightness of those that the user keeps as they are. They can still be opened from the gallery.
- The large view shows one improvement at a time, first the crop, then the brightness. A photo with both kinds has a small switch between "Crop" and "Brightness", and "Review" goes through both before the next photo.
- For the brightness, there is one picture, as large as the window allows, so the details of the photo are not shown next to it. Below are "As it is", "A little brighter" and "Brighter" as small pictures. Selecting one only shows it. "Use" and "Keep as it is" are buttons of their own.
- While the user holds the picture or the space bar, it shows the photo as it is, in the same place. All versions are loaded before the first one is shown, so nothing flickers. The space bar still presses a button that was reached with the Tab key.
- If nothing was decided yet, the view begins with "Brighter", and says that it is not in use.

*Alternative:* the versions next to each other, like crops. Rejected: small differences in brightness are easier to see in the same place, and one picture can be larger than three.

*Alternative:* all combinations next to each other. Rejected: with two crops, that would be six pictures, too small to judge.

`GET /api/brighter` returns a preview of up to 2048 pixels, cached like those of crops. `POST /api/brighter` gets the path and which version to use, `little`, `full` or none. The page can't send a strength of its own, so the server only saves versions that follow the rules. An accepted version that is not among them any more is shown as a choice of its own, as with crops.

The pictures of the crop comparison show the accepted brightness, so that the page never shows something that won't be exported.

### 7. Exports

`export_photos()` gets the accepted versions like the crops, read once at the start, and checks for each photo that it is unchanged. In `convert()`, the order is: upright, sRGB, brighter, crop, reduced size. Without a brighter version, the crop is cut out before the colour conversion, as today. With one, the whole photo is converted first, because the small copy for decision 4 needs all of it.

If a RAW file has to be developed for the export, its tones can differ from the preview on which the user accepted the brighter version. The result already says that a developed photo can look different. Nothing else is done about it.

### 8. What `run` reports

For each selected photo, the JSON document has `brighter`: `accepted`, `suggested` or nothing. A photo that the user keeps as it is has nothing, even with the option. The counts and the message have the number of both. The saved run record has the same. None of them has a lightness.

### 9. Only the TOP N is searched

The change `add-finish-step` searched all photos of the folder, so that every other weight or N has its suggestions at once. That was decided for crops, where the slow part is only done for the few photos with distant people. How light faces are has to be measured in every photo with large enough faces. In the folder of the comparisons, that is 355 of 424 photos for a TOP 50, and the owner saw no reason for it.

So Finish takes the TOP N as it is when the search starts, best first. For each kind, the app remembers which photos of this ranking were searched. If the TOP N gets others later, because of a weight, N, People Coverage or a restored photo, the page says that not all of these photos were searched. Start then goes through the TOP N again, and only decodes the new photos, because everything else is saved.

The page sends the weights and N along when it starts Finish, as it does when they change. The request for a change can still be on its way, for example in God Mode, and the search would then use another TOP N than the one on the page. Rank gets them the same way, so it also uses the weights of a page that was loaded again.

`run` selects first, and then searches the selected photos. Its N can't change afterwards.

*Alternative:* search the TOP N first, and then the others in the background. Rejected for now: it keeps the computer and a card reader busy for photos that most likely are never shown.

*Alternative:* start a search by itself when the TOP N changes. Rejected: moving a slider would start and stop searches all the time.

**The time that is left** was estimated from the average of all photos so far, and with the assumption that a tenth of the photos needs a second look. Both are wrong for dark faces. Photos that were measured before take almost no time, so the average was too low, and most photos needed a second look. In the example above, the page said 3 seconds when about 44 were left. Now:

- Only photos that have to be measured count, for the pace as well as for what is left. Which ones have saved results is known before each part starts.
- The pace is that of the last 20 of them, so it follows a part that is slower or faster than the one before.
- A second look at a photo counts as half of the first one, because the computer still has the file in memory. With 25 photos of 40 megapixels from the card, it was 0.4 for the lightness and 0.5 for the bodies.
- As soon as all faces are known, the number of photos for the other parts is known, too. Until then, it is estimated from the faces found so far.
- At first, the page gives no estimate. Several photos are measured at the same time, so the first one alone would make it far too long.

*Measured in the folder of the comparisons:* the first search with both kinds took 12 seconds for the TOP 50, with photos read from the card, and 63 seconds for all 424 photos before. If the photos were in the computer's memory, the estimate was at most two seconds off. With 60 photos read from the card, it said 12 seconds when 7 were left, so it is too long there, but no longer far too short. The page and `run` selected the same 50 photos and had the same suggestions: 7 for dark faces and 1 for a crop.

### 10. Tests without real people

As before: a fake detector, prepared values for the rule, and generated photos for the correction, such as dark areas in front of a bright one. The properties from the spec are tested as properties: nothing gets darker, at most one stop, light parts unchanged, the same in every size and with a crop.

## Risks / Trade-offs

- **[The limits come from one folder and one person, and only the first of three comparisons was passed]** → Nothing happens without the user, who can choose less or nothing. The app doesn't say that the brighter version is better.
- **[Suggestions for people with dark skin in front of something light]** → See decision 1. The user sees both versions and decides. Documented as a limit.
- **[Noise and compression become visible in brightened dark parts]** → At most one stop, and half of that for "A little brighter". The user compares the versions in one large picture before accepting.
- **[A silhouette was intended]** → Visible in the comparison.
- **[Hues change where a colour reaches its maximum]** → In the test, at most 0.3% more of the pixels reached it.
- **[Every photo of the TOP N with large enough faces has to be opened once more]** → Only with the switch on, and only the first time.
- **[Another weight or N needs another search]** → The page says so, and only the photos that are new in the TOP N take time.
- **[An earlier version refuses the data after the upgrade]** → As with formats 2 and 3. See the Migration Plan.

## Migration Plan

The upgrade to format 4 only adds an empty table. Tiers, ignored people, accepted crops, measurements and run records stay as they are.

An earlier version can't use the upgraded data. To go back, let it use another data folder with `PHOTOCURATOR_DATA`, or a complete copy of the data folder that was made before the upgrade.
