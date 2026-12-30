# Tasks

Tests and checks in the browser use generated photos, and never a folder with real photos. Only the user looks at real ones, in task 5.2.

## 1. Dates and sessions

- [x] 1.1 Add a module that reads when a photo was taken (decision 4), and use its helper in Dedup too. Verify with tests for JPEG, HEIC, TIFF, PNG and the RAW sample, a RAW file without a date in its preview, meaningless dates, a damaged and a missing file, that nothing is developed, and that the recorded results of Dedup stay the same
- [x] 1.2 Add reading the dates of many photos at the same time, kept in memory (decision 3), and grouping them into sessions. Verify with tests that a second call opens no file, that a changed photo is read again, that stopping works, and with lunch and dinner, past midnight, and gaps of exactly two hours and a second more
- [x] 1.3 Add reading the dates to `tests/benchmark.py`. Verify that it reports a time, also measure HEIC, and write the results into `design.md`

## 2. The range in the analysis and in `run`

- [x] 2.1 Add the range to `Settings` and narrow the photos in `Analysis` after listing the folder (decision 2). Verify with tests that the result of all three steps is the same as for a folder with only those photos, that photos outside the range are not measured, that a wider range only measures the added ones, that marks, accepted crops and ignored faces of the others are kept, that a renamed photo is still recognised, and that without a range no date is read
- [x] 2.2 Add the reason `other date` with its detail. Verify with tests for a photo before the range, one after it, one without a date, and that the exit code doesn't change
- [x] 2.3 Add `--from` and `--to` to `run`. Verify with tests for a date, a date with a time, only one of them, the last minute, a wrong date, a start after the end, nothing in the range, People Coverage with a range, the JSON document and the saved record
- [x] 2.4 Describe the options in the section "Command line" of `README.md`. Verify that the commands in it run as written

## 3. The range in the steps of the page

- [x] 3.1 Add the local API for the dates of a folder (decision 8). Verify with tests for the progress, the sessions, a folder that is refused, another folder while the first one is read, and that requests from other websites are refused
- [x] 3.2 Let Cull, Dedup, Rank and People use the range by the rules of decision 7, and report which one they used. Verify with tests for each branch: a complete and a stopped Cull, no Cull, Rank after Dedup without Cull, another folder, a refused range, nothing in the range, and that Finish and the export have only photos in the range
- [x] 3.3 Verify with tests that the page and `run` select the same photos with the same range, without and with People Coverage, and that the People view shows the same people after Rank and after People

## 4. The page

- [x] 4.1 Add the slider, the fields and the number of photos to Cull (decision 9). Verify in the browser with several sessions, one session, no dates, some photos without a date, a folder that is still being read, a damaged photo and another folder chosen meanwhile; with the mouse, the keyboard and the accessibility tree, in both themes and a narrow window
- [x] 4.2 Send the range with each step and with God Mode, and refuse a start after the end. Verify in the browser that the full range includes photos without a date, that a narrowed one doesn't, and that typed times are used
- [x] 4.3 Show the range in the other steps, and the note if it was changed (decision 7). Verify in the browser after Cull, after Dedup without Cull, after Rank, in Finish and in People, and that the note goes away when the handles are moved back
- [x] 4.4 Describe the slider in the sections "Cull", "Workflow" and "People" of `README.md`, with sessions, photos without a date, the clock of the camera and folders of a card. Verify each statement against the running page

## 5. Integration checks

- [x] 5.1 Update `CHECKSUMS.txt`. Verify that `shasum -a 256 -c CHECKSUMS.txt` and the full test suite pass, and that the browser console has no errors in any step
- [ ] 5.2 The user tries it with a real memory card: how long reading the dates takes, and whether two hours separate the sessions well. Verify that both answers are in `design.md`, and that the limit or decision 3 is changed if needed

## Workflow follow-up

- When archiving, change the purpose of `photo-analysis` from "every photo in a folder" to "every photo in the chosen date range of a folder". A change can't do that by itself.
