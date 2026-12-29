# Tasks

## 1. Use by several threads

- [x] 1.1 Let `Store` be used by several threads, with a lock around each query and each transaction. Verify with a test in which eight threads look up and save measurements in one store, and all of them are there afterwards
- [x] 1.2 Add a lock to `_YuNetSFace`. Verify with a test that two threads never are in the model at the same time, and that the faces of several photos are the same as one after another

## 2. Several photos at a time

- [x] 2.1 Add the method of decision 2 with the limits of decisions 3 and 4, and use it for Cull, Dedup, Rank and finding faces. Verify with tests that results are used in the order of the photos although a later one is ready first, that no more photos than allowed are taken on, and that no worker is left after Stop, after an error in a step and after a failure to save
- [x] 2.2 Use it for the photos that are left out in Rank, and for the sharpness of faces. Verify that the groups and scores of the photos that are left out are the same as one at a time, and that they still come after the photos that can be selected
- [x] 2.3 Set the existing tests that stop at an exact photo to one photo at a time. Verify that no other expectation in them changes
- [x] 2.4 Test that a folder with JPEG, HEIC and RAW photos, similar and blurry ones, and a damaged one gives identical saved values, results and problems with one and with eight photos at a time, also with People Coverage and a fake model. Verify that it passes 20 times in a row
- [x] 2.5 Test Stop, a kill and Ctrl-C with several photos at a time, on the page and in `run`. Verify that complete photos aren't decoded again, that the photo folder is unchanged, and that closing the app during a large folder doesn't wait for the whole folder
- [x] 2.6 Add a sentence about speed and memory to `README.md`. Verify it against the measurements in `design.md`

## 3. Integration checks

- [x] 3.1 Run `tests/benchmark.py` for the version before and after this change, in turns. Verify that the first run is faster, that the second run decodes nothing and isn't noticeably slower, and that the times are in `design.md`
- [x] 3.2 Update `CHECKSUMS.txt`. Verify that the full test suite and the smoke tests of the Mac and source bundles pass, and that the tests pass on Windows and Linux in CI
- [x] 3.3 The owner tries it on a folder of their own with large photos. Verify that `design.md` has the times before and after and whether the computer stayed usable, without names or details of the photos

## Workflow follow-up

- Archive the change after the owner's test and review.
