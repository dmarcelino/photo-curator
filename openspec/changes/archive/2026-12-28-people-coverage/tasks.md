# Tasks

## 1. Faces

- [x] 1.1 Move what `/api/people` does after grouping into the package, as one function for the page and the selection. Verify that the existing tests for the People view pass unchanged
- [x] 1.2 Measure the sharpness of each face as a step of its own. Verify with tests that a blurred face in a photo with a sharp background gets a low value, that the same face at two sizes gets similar values, that a second run decodes nothing, that a changed photo and another version of the model are measured again, and that `models remove people` deletes the values
- [x] 1.3 Find a first limit for sharp enough with generated faces at different sizes and blur. Verify that the values and the chosen limit are in `design.md`, and that a test keeps clearly sharp and clearly blurred faces on different sides
- [x] 1.4 Add face sharpness to the face data in `SECURITY.md`. Verify that the description matches what is saved

## 2. The selection

- [x] 2.1 Add `coverage.py` with steps 1 to 3 of decision 4. Verify with prepared values for a person outside the TOP N, more people than places, a group photo, bursts, two photos of a group, a blurry photo with a sharp face, and people without a sharp face in several photos and in one
- [x] 2.2 Add tidying up, filling and `BALANCE_APPEARANCES`. Verify with tests for a weak group photo that isn't needed, nearly equal and clearly different scores, photos without people, no people at all, and another order of the input
- [x] 2.3 Return who isn't covered and why, and the reasons for the photos. Verify with tests for each reason, for `made room` and for a group with another representing photo
- [x] 2.4 Compare small generated cases with every possible selection. Verify that no selection has more than N photos or a photo that the user left out, and that every case with less coverage than possible is explained in `design.md`
- [x] 2.5 Time the selection for 1,000 photos, 60 people and N = 50. Verify that it takes less than 0.3 seconds, or explain the difference in `design.md`

## 3. The command line

- [x] 3.1 Add finding faces, their sharpness and the selection to `run()` in `pipeline.py`, only with People Coverage. Verify with a fake model that a run without it never calls the model and gives the recorded results, and that a stopped run continues
- [x] 3.2 Add `--people-coverage` and `--alike` to `run`, with the check of the models before the start and the numbers in the message and in the JSON. Verify with tests for missing and damaged models, `--alike` alone, limits, people who aren't covered, and exit codes
- [x] 3.3 Test that neither the JSON nor the saved run record shows which photos have the same person. Verify with a run in which two photos were chosen for the same person
- [x] 3.4 Describe both options in `README.md`. Verify that the described commands work as written

## 4. The page

- [x] 4.1 Update the photos when N changes, and keep N when the user changes tabs or starts God Mode. Verify in the browser that the page and an export have the same photos after a change of N
- [x] 4.2 Add People Coverage to Rank on the server: run, stop, weights, removed and restored photos, and export. Verify with a fake model that the page and `run` select the same photos, that a stopped run gives the standard selection, that a removed photo is replaced, and that switching off gives the standard selection without decoding
- [x] 4.3 Add the switch, the labels, the number of covered people and the faces of those who aren't covered. Verify in the browser with a fake model, in the light and dark theme and with the keyboard, for everyone covered, someone not covered, no people, and models that are missing, also that God Mode then stops before Cull
- [x] 4.4 Make the slider in People also change the selection, and correct the texts that say People changes nothing. Verify in the browser that both views show the same people after moving it
- [x] 4.5 Describe People Coverage and its limits in `README.md`, also that Dedup should run first and that closed eyes aren't noticed. Verify against the running page
- [x] 4.6 Show the people at once when the user opens People and all faces of the folder are known, from Rank or from People (found in the owner's test). Verify in the browser, also that another folder and a stopped run don't show them

## 5. Integration checks

- [x] 5.1 Extend `tests/test_originals.py` with People Coverage, for a finished and a stopped run. Verify that the photo folder is unchanged and the export contains no face data. Update `CHECKSUMS.txt`, and verify that the full test suite and the smoke test of the Mac bundle pass
- [x] 5.2 Add People Coverage to `tests/benchmark.py`, and record the first and second run for the 250 generated photos in `design.md`. Verify that the second run decodes nothing
- [x] 5.3 The owner tries People Coverage on a folder of their own, and decides on the limit for sharp faces, the 5 points for balancing and whether people in only one photo get too many places. Verify that `design.md` has the decisions, without names, photos or other details about the people

## Workflow follow-up

- If people in only one photo take too many places, plan a way to leave out people by hand.
- Otherwise, plan the next step of the fork plan: judging expressions and cropping with a local vision model (M5), or the profile format (M3).
