# Tasks

## 1. Saving what is ignored

- [x] 1.1 Add format 2 with the table `ignored_face`, and the two methods of `Store` that read and change the marks. Verify with tests that an upgrade from format 1 keeps tiers, measurements and run records, that several faces are saved together or not at all, and that a mark follows a renamed photo, goes with a replaced or edited one, doesn't apply in another folder, and doesn't apply to another model or version
- [x] 1.2 Delete the marks in `models remove people`, together with the other face data. Verify with tests that no trace of them is left in the data files, that tiers set by hand and other measurements are kept, and that the command also reports deleted face data if there were only marks
- [x] 1.3 Add what is ignored to the face data in `SECURITY.md`. Verify that the description matches what is saved and deleted

## 2. The selection and the command line

- [x] 2.1 Add the function to `people.py` that divides people into those who count and those who are ignored. Verify with tests for all, some and no faces ignored, a row that splits, two ignored rows that become one, and an unmarked face that joins
- [x] 2.2 Give `with_everyone()` the marks, and `Coverage` the number of ignored people. Verify with prepared values for an ignored person who is alone in a weak photo, together with someone who counts, and alone in one of the best photos, that nobody ignored is in `missing` or causes the label for a blurred face, and that with everyone ignored the selection is the standard one
- [x] 2.3 Use the marks in `run`, and add `ignored` to the message and the JSON document. Verify with a fake model that no photo is chosen for ignored people, that `found` is the sum of the other numbers, that the message is right if everyone is ignored, and that neither the output nor the saved record says which photos show an ignored person
- [x] 2.4 Describe in the command line part of `README.md` that `run` uses what was ignored on the page. Verify against the output of a run with ignored people

## 3. The page

- [x] 3.1 Add `POST /api/people/ignore`, and the ignored people to `/api/people`. Verify with tests for ignoring and undoing, a restart, unknown faces and photos, a request that is wrong in part and changes nothing, and data that can't be written
- [x] 3.2 Make the page's selection follow the marks. Verify with a fake model that ignoring and undoing change the selection without decoding a photo, that the page and `run` select the same photos, that Rank of another folder isn't affected, and that the selection isn't made again if nothing changed
- [x] 3.3 Add the buttons, the dimmed state with "Undo", the section "Ignored" and "4 of 5 faces ignored" to the People view. Verify in the browser with a fake model, in the light and dark theme, with the keyboard and in a narrow window, also that a face stays in its place after a click, that opening a photo still works, that an open row stays open, and that an error is shown and leaves the person as they were
- [x] 3.4 Add the number of ignored people to the line above the TOP N, with its own text if everyone is ignored, and mention ignoring in the help of the switch. Verify in the browser for some, all and no people ignored
- [x] 3.5 Describe ignoring in the People part of `README.md`, including when someone counts again and people with two rows, and correct the known limit that strangers count too. Verify against the running page
- [x] 3.6 Show a face of each ignored person in Rank, next to those who are not covered and with the label "Ignored". Verify with a test that the faces are those of the ignored people, and in the browser for some, many, all and no people ignored, that selecting a face opens its photo

## 4. Integration checks

- [x] 4.1 Extend `tests/test_originals.py` with ignoring people, followed by Rank with People Coverage and an export. Verify that the photo folder is unchanged and the export contains no face data
- [x] 4.2 Update `CHECKSUMS.txt`. Verify that the full test suite and the smoke test of the Mac bundle pass
- [x] 4.3 The owner tries ignoring people on a folder of their own, and decides whether one click for each person is enough. Verify that `design.md` has the decision, without names, photos or other details about the people

## Workflow follow-up

- None: one click for each person is enough, so selecting several at once is not planned.
