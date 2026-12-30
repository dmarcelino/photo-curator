# Tasks

Start when `add-finish-step` is implemented and archived.

## 1. The rule and the correction

- [ ] 1.1 Make the choice of the main faces a function that crops and this change share. Verify that all tests for crops pass without any change
- [ ] 1.2 Add the module with the rule and the strength from decisions 1 and 2. Verify with values for each scenario of the spec, for exactly 30 and exactly 20, and for one, two and five main faces
- [ ] 1.3 Add the correction from decisions 3 and 4. Verify with generated photos that nothing gets darker, that no part gets more than one stop brighter, that parts with a lightness over 85 stay the same within rounding, that grey stays grey, and that there is no light or dark seam at the edge between a dark and a light area
- [ ] 1.4 Verify with tests that the result is the same within 2 of 100 in lightness for 1024, 2048 and 6000 pixels, and for a crop compared with that part of the whole photo, and that very small and very narrow photos work
- [ ] 1.5 Measure time and memory for a photo of 40 megapixels, alone and with four processes at the same time. Record both in `design.md`, and verify that four at the same time don't take several times as long for each photo

## 2. Measuring and saving

- [ ] 2.1 Measure the lightness of the faces and of the rest of the photo. Verify with generated photos with known values, also with a Display P3 profile and rotated ones, that a second run decodes nothing, that a stopped run continues, and that a photo that can't be read doesn't stop the others
- [ ] 2.2 Add format 4 with the table `brighter`, and saving, reading and deleting. Verify with tests for the upgrade from formats 1, 2 and 3, a restart, and a renamed, edited, replaced and copied photo
- [ ] 2.3 Verify with tests that `models remove people` deletes the lightness and keeps accepted versions, and that nothing of the lightness is left in the file with the data
- [ ] 2.4 Describe in `SECURITY.md` what is saved and how it is deleted. Verify each statement against a test

## 3. Exports and `run`

- [ ] 3.1 Apply accepted versions in `export.py`. Verify with tests for all eight orientations, a Display P3 profile, a 16-bit greyscale image, a transparent image, with and without a crop, with and without reducing, a RAW file with a large and with a small preview, no metadata, a photo changed since, a change during an export, and exact copies with a note for Original files
- [ ] 3.2 Add the search to `pipeline.py`, shared by Finish and `run`, and `--suggest-brighter` with the numbers in the message and `brighter` in the JSON document. Verify with a fake detector that the page and `run` give the same suggestions, that the TOP N is the same with and without it, that nothing is measured if it is off, and that faces are looked for only once together with crops and People Coverage
- [ ] 3.3 Describe the option and which profile applies brighter versions in `README.md`. Verify that the examples work as written

## 4. Finish

- [ ] 4.1 Add the switch and the routes for the preview and for accepting and undoing. Verify with tests that a strength from the page is refused, that only photos of the ranked folder are served, that an error while saving is returned, and that accepted versions are returned without the switch
- [ ] 4.2 Add the labels, thumbnails, numbers and "Review" for both kinds. Verify in the browser for photos with only a crop, only a brighter version, both and none, and after changing the weights, N and removed photos
- [ ] 4.3 Add the comparison to the large view. Verify in the browser with horizontal and vertical photos, with and without an accepted crop, in the light and dark theme, with the keyboard, in a narrow window, and that an error leaves the photo as it was
- [ ] 4.4 Let God Mode look for brighter versions, and name what is missing. Verify in the browser with each combination of the two switches, and without people recognition
- [ ] 4.5 Describe when there is a suggestion, reviewing, undoing and the known limits in `README.md`, also the one about dark skin. Verify each statement against a test or the running page

## 5. Integration checks

- [ ] 5.1 Extend `tests/test_originals.py` with an accepted brighter version and both exports. Verify that the photo folder is unchanged, and that exports and results don't say how light a face is
- [ ] 5.2 Add the search and an export to `tests/benchmark.py`, and record the first and second run for the 250 generated photos in `design.md`. Update `CHECKSUMS.txt`, and verify that the full test suite and the smoke test of the Mac bundle pass
- [ ] 5.3 The owner compares up to 10 pairs from another folder without knowing which is which, with the rule set before: at least 7 of 10 preferred, and none unnatural. If there are any, pairs with a lightness from 24 to 30 are counted separately too. Verify that `design.md` has the result and the decision on the limit of 30, without names, photos or other details about the people

## Workflow follow-up

- If task 5.3 fails only for faces from 24 to 30, lower the limit to 25. If it fails for darker ones too, don't release the feature.
- If it is passed clearly, decide whether `run` may get an option that applies suggestions without asking. That would be a change of its own.
