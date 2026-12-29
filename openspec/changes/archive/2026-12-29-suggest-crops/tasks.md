# Tasks

## 1. Finding bodies

- [x] 1.1 Let `models.py` take the name and the install command from the entry, so that it isn't only about people recognition. Verify that the existing tests for models, `doctor` and People pass, with unchanged texts for people recognition
- [x] 1.2 Add `bodies.py` with the entry for NanoDet, its input and the decoding of its output. Verify with prepared output that boxes are right for horizontal, vertical and square photos and that only people are returned, and once by hand with the real file on a generated or freely licensed photo
- [x] 1.3 Add the measurement of bodies, with the size of the upright photo. Verify with a fake detector that a second run decodes nothing, that a stopped run continues, and that a photo that can't be read doesn't stop the others
- [x] 1.4 Add `models install crops` and `models remove crops`, and the check in `doctor`. Verify with tests for a first, repeated and damaged installation, for missing people recognition, for `--from`, and that removing keeps people recognition, face data, marks and accepted crops
- [x] 1.5 Describe the pack in `README.md`, and the body data and the additional download in `SECURITY.md`. Verify that the described commands work as written

## 2. The rules

- [x] 2.1 Add `crops.py` with the choice of candidates. Verify with values for distant people, a portrait, a wide group, no faces and faces under 40 pixels
- [x] 2.2 Add the suggestion in the shape of the photo. Verify with values for each zoom, a body that wasn't found, a body at the edge of the photo, a person who would be cut, the direction in which people look, and the smallest size, also that all bodies and faces are in every suggestion for many random arrangements
- [x] 2.3 Add the vertical suggestion with people next to the main people. Verify with values for a neighbour without a face, a neighbour who doesn't fit, a crowd, and photos that are vertical or square, also for many random arrangements that nobody is cut
- [x] 2.4 Describe when there is a suggestion, and the known limits, in `README.md`. Verify each statement against a test

## 3. Accepted crops

- [x] 3.1 Add format 3 with the table `crop`, and saving, reading and deleting a crop in `store.py`. Verify with tests for the upgrade from formats 1 and 2, a restart, and a renamed, edited, replaced and copied photo
- [x] 3.2 Apply crops in `export.py`. Verify with tests for all eight orientations, the size with and without reducing, the colours, no metadata, a crop that changes during an export, and exact copies with a note for Original files
- [x] 3.3 Handle RAW files with a small preview. Verify with the RAW file in `tests/data` and a prepared developed image that the exported part is the one from the preview, also if the shapes differ
- [x] 3.4 Describe in `README.md` which profile applies crops, and verify it with an export of each

## 4. Rank and `run`

- [x] 4.1 Add the switch to `Settings` and the search for bodies to `pipeline.py`, shared by the page and `run`. Verify with a fake detector that both give the same suggestions, that the TOP N is the same with and without it, and that nothing is measured if it is off
- [x] 4.2 Add `--suggest-crops`, the numbers in the message, and `crop` in the JSON document. Verify with tests for no, some and accepted suggestions, a missing model file, and a run without the option that applies an accepted crop
- [x] 4.3 Describe the option in `README.md`, and verify that the example works as written

## 5. The page

- [x] 5.1 Add the switch and the routes for a preview and for accepting and undoing a crop. Verify with tests that a box from the page is refused, that only photos of the chosen folders are served, that an error while saving is returned, and that accepted crops are returned without the switch
- [x] 5.2 Add the labels, the cropped thumbnails and the line with the number and "Review". Verify in the browser for no, one and many suggestions, and after changing the weights, N and removed photos
- [x] 5.3 Add the comparison to the large view. Verify in the browser with one and two suggestions, horizontal and vertical photos, in the light and dark theme, with the keyboard, in a narrow window, and that an error leaves the photo as it was
- [x] 5.4 Say for Original files that crops don't apply. Verify in the browser with and without accepted crops
- [x] 5.5 Describe reviewing, accepting and undoing in `README.md`. Verify against the running page

## 6. Integration checks

- [x] 6.1 Extend `tests/test_originals.py` with suggestions, an accepted crop and both exports. Verify that the photo folder is unchanged, and that exports and results don't say where people are
- [x] 6.2 Add suggestions to `tests/benchmark.py`, and record the first and second run for the 250 generated photos in `design.md`. Update `CHECKSUMS.txt`, and verify that the full test suite and the smoke test of the Mac bundle pass
- [ ] 6.3 The owner tries it on another folder of their own, and decides separately on the horizontal and the vertical suggestions, on people next to the main people, and on the limit of 1.4. Verify that `design.md` has the decisions, without names, photos or other details about the people

## Workflow follow-up

- If the vertical suggestions are rarely right, switch them off and keep the others.
- If the rules are often wrong about the composition, test a model that scores crops before adding more rules.
