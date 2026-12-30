# Tasks

Start when `add-finish-step` and `include-small-models` are implemented.

## 1. The rule and the correction

- [x] 1.1 Make the choice of the main faces a function that crops and this change share. Verify that all tests for crops pass without any change
- [x] 1.2 Add the module with the rule and the strength from decisions 1 and 2. Verify with values for each scenario of the spec, for exactly 30 and exactly 20, and for one, two and five main faces
- [x] 1.3 Add the correction from decisions 3 and 4. Verify with generated photos that nothing gets darker, that no part gets more than one stop brighter, that parts with a lightness over 85 stay the same within rounding, that grey stays grey, and that there is no light or dark seam at the edge between a dark and a light area
- [x] 1.4 Verify with tests that the result is the same within 2 of 100 in lightness for 1024, 2048 and 6000 pixels, and for a crop compared with that part of the whole photo, and that very small and very narrow photos work
- [x] 1.5 Measure time and memory for a photo of 40 megapixels, alone and with four processes at the same time. Record both in `design.md`, and verify that four at the same time don't take several times as long for each photo

## 2. Measuring and saving

- [x] 2.1 Measure the lightness of the faces and of the rest of the photo. Verify with generated photos with known values, also with a Display P3 profile and rotated ones, that a second run decodes nothing, that a stopped run continues, and that a photo that can't be read doesn't stop the others
- [x] 2.2 Add format 4 with the table `brighter`, and saving, reading and deleting. Verify with tests for the upgrade from formats 1, 2 and 3, a restart, and a renamed, edited, replaced and copied photo
- [x] 2.3 Verify with tests that `models remove people`, `models remove crops` and **Delete face data** delete the measured lightness and keep accepted versions, and that nothing of the measurement is left in the file with the data
- [x] 2.4 Describe in `SECURITY.md` what is saved and how it is deleted. Verify each statement against a test

## 3. Exports and `run`

- [x] 3.1 Apply accepted versions in `export.py`. Verify with tests for all eight orientations, a Display P3 profile, a 16-bit greyscale image, a transparent image, with and without a crop, with and without reducing, a RAW file with a large and with a small preview, no metadata, a photo changed since, a change during an export, and exact copies with a note for Original files
- [x] 3.2 Add the search to `pipeline.py`, shared by Finish and `run`, and `--suggest-brighter` with the numbers in the message and `brighter` in the JSON document. Verify with a fake detector that the page and `run` give the same suggestions, that the TOP N is the same with and without it, that nothing is measured if it is off, and that faces are looked for only once together with crops and People Coverage
- [x] 3.3 Describe the option and which profile applies brighter versions in `README.md`. Verify that the examples work as written

## 4. Finish

- [x] 4.1 Add the switch and the routes for the preview and for accepting and undoing. Verify with tests that a strength from the page is refused, that only photos of the ranked folder are served, that an error while saving is returned, and that accepted versions are returned without the switch
- [x] 4.2 Add the labels, thumbnails, numbers and "Review" for both kinds. Verify in the browser for photos with only a crop, only a brighter version, both and none, and after changing the weights, N and removed photos
- [x] 4.3 Add the comparison to the large view. Verify in the browser with horizontal and vertical photos, with and without an accepted crop, in the light and dark theme, with the keyboard, in a narrow window, and that an error leaves the photo as it was
- [x] 4.4 Let God Mode look for brighter versions, and name what is missing. Verify in the browser with each combination of the two switches, without people recognition, and with a damaged model file
- [x] 4.5 Describe when there is a suggestion, reviewing, undoing and the known limits in `README.md`, also the one about dark skin. Verify each statement against a test or the running page

## 5. Integration checks

- [x] 5.1 Extend `tests/test_originals.py` with an accepted brighter version and both exports. Verify that the photo folder is unchanged, and that exports and results don't say how light a face is
- [x] 5.2 Add the search and an export to `tests/benchmark.py`, and record the first and second run for the 250 generated photos in `design.md`. Update `CHECKSUMS.txt`, and verify that the full test suite and the smoke test of the Mac bundle pass
- [x] 5.3 The owner compares up to 10 pairs without knowing which is which, with the rule set before: at least 7 of 10 preferred, and none unnatural. Pairs with a lightness from 24 to 30 are counted separately too. Verify that `design.md` has the result and the decision on the limit of 30, without names, photos or other details about the people. **Done, and not passed: 6 of 10.** At the request of the owner, the photos came from the same folder, without those of the first test
- [x] 5.4 (**taken back in 6.1**) Only suggest a brighter version if the brightest parts of the photo have a lightness of at least 70. Verify with tests for the limit, for what is measured, and that values measured before are measured again. Update the spec, `README.md`, `SECURITY.md` and `CHECKSUMS.txt`, and verify that the full test suite passes
- [x] 5.5 (**done, and not passed: 4 of 10, and one brighter version unnatural**) The owner compares 10 pairs that they haven't judged yet, chosen with the new condition, with the same rule as in 5.3. Verify that `design.md` has the result, without names, photos or other details about the people

## 6. Suggest generously, and let the user choose

- [x] 6.1 Remove the condition for bright parts from the rule and the measurement. Verify with tests that a photo without anything bright gets a suggestion, and that nothing of the condition is left in the code
- [x] 6.2 Save "Keep as it is" in the table `brighter`. Verify with tests for a restart, a renamed, edited and copied photo, the change between all choices, and that nothing is left of the numbers of an undone version
- [x] 6.3 Offer "A little brighter" with half of the stops. Verify with tests that the page can't choose another strength, that previews and exports show the chosen one, and that an accepted version stays the same if the rules change
- [x] 6.4 Show one large picture with the choices below, and the photo as it is while the picture or the space bar is held. Verify in the browser with a mouse, touch and the keyboard, horizontal and vertical photos, with and without an accepted crop, in both themes, in narrow windows, and with errors while loading and saving
- [x] 6.5 Use the label "Dark faces", and leave out photos that the user keeps as they are in the label, the numbers, "Review" and `run`. Verify with tests and in the browser that they can still be changed later
- [x] 6.6 Update `README.md`, `SECURITY.md` and `CHECKSUMS.txt`. Verify each statement against a test or the running page, and that the full test suite and the smoke test of the Mac bundle pass

## 7. Search only the TOP N

- [x] 7.1 Let Finish look for crops and brighter versions only in the TOP N, and remember which photos were searched. Verify with tests that no other photo is decoded, that another N, a weight and a restored photo are reported as not searched, that the next search only decodes those, and that a search for an earlier ranking or TOP N doesn't count for others
- [x] 7.2 Let `run` look only in the selected photos, also with People Coverage. Verify with tests that no other photo is decoded, and that the page and `run` still give the same suggestions
- [x] 7.3 Estimate the time that is left from the pace of the last photos and from the photos that are really left. Verify with a prepared clock that photos measured before don't make it too short, and in a real folder that it is close to the time that was needed
- [x] 7.4 Update `README.md`, `tests/benchmark.py` and `CHECKSUMS.txt`. Verify that the full test suite, the browser checks and the smoke test of the packages pass
- [x] 7.5 Fix what a code review found: start Finish with the weights and N of the page, and let `run` report a photo that fails for both kinds for each of them. Verify with tests that fail without the fix, and in the browser with a slow request for the weights

## Workflow follow-up

- Task 5.5 failed. The owner then decided to keep the feature as a suggestion with more choice: see "What the three comparisons say together" in `design.md`, and section 6.
- A comparison with the TOP 50 of another event is not part of this change.
- If such comparisons are passed clearly, decide whether `run` may get an option that applies suggestions without asking. That would be a change of its own.
