# Tasks

## 1. The search as a step of its own

- [x] 1.1 Let `Analysis` in `pipeline.py` use the photos of an earlier ranking. Verify with tests that a photo changed since is reported as a problem, that a new file in the folder is not measured, and that all existing tests for the pipeline pass
- [x] 1.2 Keep the suggestions and whether the search is complete in one object of the ranking, and add `run_finish()` with the routes for running, stopping and progress. Verify with a fake detector that it gives the same suggestions as `run`, that faces known from Rank or People are not decoded again, that a stopped search continues, and that the TOP N is the same before, during and after it
- [x] 1.3 Refuse the search without a ranking, for another folder, while Rank or the search is running, with nothing switched on, and with a missing or damaged model file. Verify each with a test that nothing was measured, and that the result of a search for an earlier ranking doesn't get into a newer one
- [x] 1.4 Remove the search for crops from `run_rank()`. Verify with tests that Rank with suggestions switched on looks for no faces unless People Coverage is on, and for no bodies, and that the texts and numbers of its progress are right with and without People Coverage
- [x] 1.5 Move the tests in `tests/test_crops_page.py` and `tests/test_originals.py` to the new step. Verify that their expectations about suggestions, accepted crops and exports are unchanged, and that the tests for `run` pass without any change

## 2. The same TOP N in both steps

- [x] 2.1 Return the thumbnail of the whole photo and the cropped one separately, and mark the ranking when a photo is kept or no longer kept because of a mark in Cull. Verify with tests for a mark in the ranked folder and in another one, a change between sharp and soft, and that Rank clears it
- [x] 2.2 Add the tab and the explanation of Finish, and show the ranking in Rank and Finish without another start. Verify in the browser: Rank, Finish and back; other weights and TOP N; through Cull, Dedup and People without starting them; another folder; Cull or Dedup run again; quick changes between steps; and in the network log that no step is started
- [x] 2.3 Show the note for a ranking from before a change in Cull. Verify in the browser that it appears in both steps and is gone after Rank
- [x] 2.4 Let photos be removed and restored in both steps, on the cards and in the large view, and show who appears in both. Verify in the browser that Rank and Finish agree after each of them, also with People Coverage

## 3. Finish

- [x] 3.1 Move the switch, the labels, the cropped thumbnails, "Review" and the comparison to Finish, with Start only if an improvement is switched on. Verify in the browser with no, one and many suggestions, with a stopped search, with an accepted crop without the switch, and that Rank shows whole photos with their scores
- [x] 3.2 Move the export to Finish, with the number of photos on the button. Verify in the browser without a search, during a search, with fewer photos than TOP N, with removed photos, after a reload during an export, and that progress and "Stop export" are visible in every step
- [x] 3.3 Let God Mode end in Finish. Verify in the browser with and without suggestions, with a missing model for each switch, with a folder without usable photos, and when it is stopped in each step
- [x] 3.4 Check the layout. Verify with screenshots of Rank and Finish at 1400 × 900 pixels that the export button is visible without scrolling, and at 420 and 700 pixels that all five tabs can be used, in the light and dark theme and with the keyboard

- [x] 3.5 Without a chosen output folder, export to a new folder with today's date in Downloads. Verify with tests that a second export gets a new folder, that Downloads as the photo folder and missing Downloads are refused, and that the Linux and macOS folders are found; and in the browser that the page says where the photos go
- [x] 3.6 Convert several photos at the same time in an export, as many as are measured at once. Verify with tests that the files, failures and notes are the same as one by one, that photos in progress count after stopping, and that a missing folder ends it; and measure the time
- [x] 3.7 Take a photo that is removed in Finish out without a replacement, and keep replacing it in Rank. Verify with tests with other weights, another TOP N, an export, restoring, ranking again and People Coverage; and in the browser that both steps show the same photos and say how many were removed in Finish
- [x] 3.8 Correct what the code review found: another folder that is chosen during the last step of God Mode, a removed photo while the page asks for progress, and a Rank that was stopped early. Verify the first and the last one in the browser, and the last one with tests

## 4. Documentation

- [x] 4.1 Describe Finish in `README.md`: the workflow, God Mode, crop suggestions and the export, and correct every link to a section that gets another name. Verify each statement against the running page, and that every link within the file leads to a heading
- [x] 4.2 Correct `docs/index.html` and the three `READ ME.txt` files where they say that God Mode ends in Rank or that the export is there. Verify by searching for "Rank", "God Mode" and "Export" that no old description is left

## 5. Integration checks

- [x] 5.1 Time Rank and the search separately in `tests/benchmark.py`. Record both for the 250 generated photos in `design.md`, next to the earlier numbers, and verify that together they don't take noticeably longer than before
- [x] 5.2 Update `CHECKSUMS.txt`. Verify that the full test suite and the smoke test of the Mac bundle pass
- [x] 5.3 The owner uses it for a folder of their own, from Cull to the export and back to Rank at least once. Verify that `design.md` says what they decided, without names, photos or other details about the people

## Workflow follow-up

- Next change: brighter faces, as a second improvement in Finish.
- The trial of the crops on another folder, task 6.3 of `suggest-crops`, is still open and can be done together with task 5.3.
