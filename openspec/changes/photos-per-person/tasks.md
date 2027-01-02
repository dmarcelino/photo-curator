# Tasks

Group 1 changes no behaviour: the number exists only in `curator/coverage.py`, and everything calls it with 2 while People Coverage is on.

## 1. The steps for any number

- [x] 1.1 Save what the present code selects, as expected values: a new test in `tests/test_coverage.py` with the cases of `a_case()` and some larger ones, and a checksum or list of their selections. Verify that it passes before anything else changes.
- [x] 1.2 Let `appearances()`, step 3, `_needs()` and the end of `cover()` in `curator/coverage.py` work for any number, given to `cover()` and `choose()` as an argument (design decision 3). Verify that the test of 1.1 and every existing test of `tests/test_coverage.py` pass with 2, and add tests for 1, 3 and 10: each scenario of "Everyone as often as the user chose", and for the small cases that no selection has more than N photos or a photo that was left out, and that the order of the photos doesn't matter.
- [x] 1.3 Measure the time with 10: 1,000 photos, 60 people and N = 50, and 3,000 photos, 150 people and N = 500. Write the numbers into `design.md`. Verify with `test_a_large_folder_is_fast`, which also runs with 10 and stays below its limit. If the large case takes more than about 3 seconds, make the steps faster without changing what they select.
- [x] 1.4 Add `reached` and the groups of the selected photos to `Coverage`, and let `without()` count again (design decision 4). Verify with new tests in `tests/test_coverage.py`: a burst counts once, a face that isn't sharp enough doesn't count, and a removed photo lowers the number.
- [x] 1.5 After the review: from 3 on, make a second selection in which earlier appearances come first, and use the better one (design decision 3). Verify in `tests/test_coverage.py` with a small case that loses someone's second photo without it, with many random cases, and that the test of 1.1 still passes.

## 2. The setting, and `run`

- [x] 2.1 Make `people_coverage` a whole number from 0 to 10 with the default 0 in `curator/pipeline.py`, and hand it on in `with_everyone()` and `run()`. Put it into `made_from` in `web/session.py`. Change the tests that give `True` or `False` to 2 or 0. Verify with `tests/test_settings.py` and `tests/test_invalid_requests.py` (−1, 11, 2.5 and `true` are refused), `tests/test_state_answer.py`, `tests/test_answers.py`, and a new test in `tests/test_people_coverage_page.py` that changes only the number after Rank and gets another selection without decoding a photo.
- [x] 2.2 Let `--people-coverage` take an optional number in `curator/cli.py`, which means 2 without one, and say in the message and the JSON document how many people were reached. Verify with new tests in `tests/test_people_run.py` for the scenarios of "Run with People Coverage": with a number, without one, the folder directly after it, and `--alike` together with 0. Verify in `tests/test_people_coverage_page.py` that the page and `run` select the same photos with 1 and 3.
- [x] 2.3 Update `README.md` (the steps of People Coverage, the number, what "at least 3 times" counts, the examples of the command line and the folder that comes first) and the paragraph about results in `SECURITY.md`. Verify by running the commands of the README, and by reading both against the specs of this change.

## 3. The page

- [x] 3.1 Replace the checkbox in Rank by the slider (design decision 6): the label with the number or "off", the value as a number, the check of people recognition only when it leaves 0 or returns to it, and the same in a second window. Verified by: `tests/test_architecture.py` (ids and limits), and a new scenario in `tests/browser_smoke.py` that moves the slider after Rank, sees another selection, goes back to 0, and sees the number again after a reload. By hand in the demo, without people recognition: the box for the installation appears once and doesn't flicker.
- [x] 3.2 Give the page `reached` and its number in `who_appears()`, and say it in the line above the photos, with the texts of design decision 4. Verified by: `tests/test_answers.py` for the fields, new tests in `tests/test_people_coverage_page.py` for each scenario of "Showing how often people appear", and the scenario of 3.1 for the text on the page. By hand in the demo: the line with someone who is missing and with ignored people.

## 4. Documents and the whole

- [x] 4.1 Update `ARCHITECTURE.md`: in the index, what this change replaced in [people-coverage], the link to this design, and the term "Coverage". Verify with `tests/test_architecture.py`, and check with `groma view coverage --plain` whether the map still describes `coverage.py` correctly.
- [x] 4.2 Run all tests and the linter once on the final state, `tests/browser_smoke.py` with the scenarios of this change, and `openspec validate photos-per-person --strict`. Verify that all pass, and report what was checked by hand and what is left to CI.

## Workflow follow-up

- Commit group 1 (1.2 changes the code without changing a selection) apart from group 2 and 3, when the owner asks for commits.
- Archive the change after review, which syncs the specs. Then change the link to this design in `ARCHITECTURE.md` to the archive.
