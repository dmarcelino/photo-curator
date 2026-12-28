# Tasks

## 1. Models

- [x] 1.1 Add `faces.py` with the face, the model entry and the entry for YuNet and SFace, and `models.py` with checking files by size and SHA-256. Verify with tests for a correct, a missing, a cut-off and a changed file, and that importing the package still doesn't load Flask
- [x] 1.2 Add `models install people` with `--from FOLDER`. Verify with tests against a local server for a first installation, a repeated one, a wrong file, a broken connection and an installation from a folder, and by running the real command once
- [x] 1.3 Report people recognition in `doctor`. Verify with tests for installed, not installed and damaged, and that `packaging/smoke_test.py` still passes for the Mac bundle
- [x] 1.4 Describe both `models` options, the size, the sources and the licences in `README.md`, and the exception to working offline in `README.md` and `SECURITY.md`. Verify that no text still says that the app never makes any request

## 2. Finding faces

- [x] 2.1 Add the adapter for YuNet and SFace with detection at two sizes and merged results. Verify with tests for merging overlapping boxes and for boxes at the edge of a photo, and with a test on generated photos that runs only where the models are installed
- [x] 2.2 Save faces as a measurement per model. Verify with a fake model that a second run decodes nothing, that a photo without faces is not measured again, that a changed photo is, and that two models keep separate data
- [x] 2.3 Add the step to `Analysis`, for all photos of the folder. Verify with tests for blurry, similar and unreadable photos, and that a stopped run continues

## 3. Grouping

- [x] 3.1 Add `people.py`. Verify with prepared vectors for one person in several photos, two similar faces in one photo, a chain, a single face, small faces, equal similarities, another vector length, and another order of the input
- [x] 3.2 Measure grouping of 5,000 faces, and record time and memory in `design.md`. Verify that it takes less than 5 seconds, or explain the difference there

## 4. The page

- [x] 4.1 Add People to the run, stop and progress routes, and `/api/people` with the limit. Verify with a fake model that another limit gives other groups without decoding, and that the TOP N is the same before and after People
- [x] 4.2 Add `/api/face` with its own thumbnail folder. Verify with tests for a rotated photo, a face at the edge, a path outside the photo folder and a number that doesn't exist
- [x] 4.3 Add the People tab with its three parts, the slider, the opening of photos, and the explanation when the models are missing or damaged. Verify in the browser with a fake model, in the light and dark theme, and that Cull, Dedup, Rank and God Mode look and work as before
- [x] 4.4 Describe the People view and its limits in `README.md`. Verify against the running page
- [x] 4.5 Show groups with only cut-off faces under "Only partly visible". Verify with tests for faces at each edge, a cut-off face in the row of a completely visible one, and small faces at the edge, and in the browser
- [x] 4.6 Add "Show all" to rows that are too long for the window. Verify in the browser that all faces can be reached with a mouse and with the keyboard, that the row stays open when the slider moves, and that short rows have no button

## 5. Privacy

- [x] 5.1 Add `models remove people`. Verify with tests that the files, face data and thumbnails are gone, that a known vector is no longer in any file of the data folder, and that marks and other measurements are kept
- [x] 5.2 Describe the face data and how to delete it in `SECURITY.md`, including damaged databases that were kept aside. Verify that the described command works as written
- [x] 5.3 Extend `tests/test_originals.py` with People, for a finished and a stopped run. Verify that the photo folder is unchanged, and that an export after People contains no face data

## 6. Integration checks

- [ ] 6.1 **Partly verified.** The checksums are updated, the test suite passes on macOS and Linux, and the source and Mac bundles pass their smoke test. Not run on Windows yet. Update `CHECKSUMS.txt`, and verify that the full test suite passes on macOS, Windows and Linux, and the source and Mac bundles build and pass their smoke test
- [x] 6.2 Measure People for the 250 generated photos, for a first and a second run, and record both in `design.md`. Verify that the second run decodes nothing
- [x] 6.3 The owner runs People on a folder of their own and decides whether the models are good enough, and which starting values to use. Verify that `design.md` has the decision, without names, photos or other details about the people

## Workflow follow-up

- If the models are not good enough, plan a change that tries AuraFace with the same photos.
- Otherwise, plan the Family profile, which selects photos so that everyone appears.
