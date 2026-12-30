# Design

## Context

See `proposal.md` for the motivation. **This change builds on `add-finish-step`.** Start it when that one is implemented and archived, and check the statements about Finish here against the result.

What shapes the approach:

- Finish has a search of its own for improvements, and one object in the ranking for what was found.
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

A photo gets a suggestion if the median of its main faces is under 30, and at least 20 lower than the rest of the photo. 30 is in the middle between the darkest faces for which the correction didn't help and the lightest for which it did. No face between 24 and 35 was tested, so task 5.3 looks at those separately.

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

For the 7 photos, this differed from the tested version by less than 0.3 of 100 in lightness for 99% of the pixels. At 40 megapixels, it took about 1 s.

Two things to avoid: for float values, a matrix product with `@` over a whole photo was extremely slow when several processes ran at the same time, because each started its own threads. `cv2.transform()` doesn't have this problem. And converting 8 bits to linear light needs only a table of 256 values.

### 5. What is saved

- **Measurement:** the step `faces:<model id>:lightness`, with the lightness of each face and of the rest of the photo. Its version includes the one of the faces, as for their sharpness. Its name begins like the other face data, so `models remove people` deletes it. It is made from a copy of 1600 pixels, with the colour conversion of an export.
- **Accepted versions:** format 4 adds the table `brighter`, with one row per photo that is deleted with it: `stops`, `dark` and `light` from decision 3. With these three numbers, an accepted version stays the same if the rule or the limits change later. If the correction itself is ever changed, the old one has to stay for them. A comment at the function says so.

Photos that OpenCV doesn't read upright get no suggestion, for the same reason as with crops: the faces would be in another place than in the export.

### 6. The page

- Finish gets the switch "Suggest brighter faces" below the one for crops. One search looks for everything that is switched on. Faces are looked for only once.
- Cards have the label "Brighter suggested" or "Brightened", next to the one for crops, and the thumbnail shows what was accepted.
- The line above the photos has the numbers for crops and for brighter versions. "Review" goes through all photos with any suggestion.
- The large view compares one improvement at a time, first the crop, then the brightness. For the brightness, there are two pictures, "As it is" and "Brighter", each with a button below it, and both with the accepted crop. A photo with both kinds has a small switch between "Crop" and "Brightness", and "Review" goes through both before the next photo.

*Alternative:* all combinations next to each other. Rejected: with two crops, that would be six pictures, too small to judge.

`GET /api/brighter` returns the preview, cached like those of crops. `POST /api/brighter` gets the path and whether to use it. The page can't send a strength of its own, so the server only saves versions that follow the rules.

The pictures of the crop comparison show the accepted brightness, so that the page never shows something that won't be exported.

### 7. Exports

`export_photos()` gets the accepted versions like the crops, read once at the start, and checks for each photo that it is unchanged. In `convert()`, the order is: upright, sRGB, brighter, crop, reduced size. Because the crop is cut out before the colour conversion today, the small copy for decision 4 is made first, from the whole photo.

If a RAW file has to be developed for the export, its tones can differ from the preview on which the user accepted the brighter version. The result already says that a developed photo can look different. Nothing else is done about it.

### 8. What `run` reports

For each selected photo, the JSON document has `brighter`: `accepted`, `suggested` or nothing. The counts and the message have the number of both. The saved run record has the same. None of them has a lightness.

### 9. Tests without real people

As before: a fake detector, prepared values for the rule, and generated photos for the correction, such as dark areas in front of a bright one. The properties from the spec are tested as properties: nothing gets darker, at most one stop, light parts unchanged, the same in every size and with a crop.

## Risks / Trade-offs

- **[The limits come from one folder and one person, and the test was passed exactly]** → Nothing happens without the user, and task 5.3 repeats the comparison with another folder before anyone relies on it.
- **[Suggestions for people with dark skin in front of something light]** → See decision 1. The user sees both versions and decides. Documented as a limit.
- **[Noise and compression become visible in brightened dark parts]** → At most one stop. The user can enlarge both versions before accepting.
- **[A silhouette was intended]** → Visible in the comparison.
- **[Hues change where a colour reaches its maximum]** → In the test, at most 0.3% more of the pixels reached it.
- **[Every photo with faces has to be opened once more]** → Only with the switch on, and only the first time.
- **[An earlier version refuses the data after the upgrade]** → As with formats 2 and 3. See the Migration Plan.

## Migration Plan

The upgrade to format 4 only adds an empty table. Tiers, ignored people, accepted crops, measurements and run records stay as they are.

An earlier version can't use the upgraded data. To go back, let it use another data folder with `PHOTOCURATOR_DATA`, or a complete copy of the data folder that was made before the upgrade.
