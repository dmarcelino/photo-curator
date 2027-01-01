# Proposal

## Why

A step of the page doesn't remember the settings it ran with, so a later step can't tell whether an earlier result still fits. Rank builds on the last Dedup also when Dedup was made with another file type or RAW+JPG setting: with a RAW and a JPG of one shot, Dedup for all types keeps the JPG, and a Rank for "RAW only" then says "No RAW images to rank", while `python -m curator run --type raw` selects the RAW. With "keep RAW" in Rank, the page ranks the JPG and the command line the RAW.

Three smaller things say more than is true or don't do what the spec says. Dedup counts a photo that it couldn't read as unique ("4 unique of 4 … couldn't read 1 file"). A step that is ended by something that is no usual error has `outcome` `failed` but keeps its last progress text, where the spec says that the status begins with "Error". And the app takes `…/photos/`, a link to the folder, or another case of its name for another folder than `…/photos`, so a Rank that is asked for in that way ignores the Cull.

This is the second half of the work that began with `one-definition-of-a-setting`, which named these four points as not part of it.

## What Changes

Each item says whether a user can see a difference, and what it means for `python -m curator run`.

1. **Each result records the settings it was made with.** The entry of each step in what the app remembers holds the whole settings value that the step ran with, including its dates. The entry's own field for the range of dates goes: the range is read from the recorded settings. The answers keep their `range` field, with the same values. Not visible by itself. *Command line:* no change. It holds nothing between two runs.
2. **Rank builds on a Dedup only if it was made with the same file type and RAW+JPG setting.** Otherwise Rank does what it does today after the user changed a mark in Cull: it uses the photos that Cull kept (or all photos of the folder, without a complete Cull), applies the file type and the pair setting itself, and its status says what was changed and to run Dedup again. Rank and Finish also say so above the photos, where they say that a mark was changed, so that it is seen after God Mode and after a reload too. Visible: the two cases above now give the photo that the command line selects, with that note, in place of "No RAW images to rank" or the other half of the pair. No other setting makes a result outdated; a table says so for every setting, and a test fails for a setting that nobody classified. *Command line:* no change. It always runs Cull, Dedup and Rank with one set of settings.
3. **Which dates Rank uses follows from that.** Without a complete Cull, Rank takes the dates of the Dedup that it builds on. If it doesn't build on it, it uses the selected dates, as it does today when Cull was started again after that Dedup and stopped. The app still decides this, not the page. Visible only without a Cull, and only with a narrowed range.
4. **Dedup's final status counts only the photos it could read.** "3 unique of 3 (100%) · 0 dupes · couldn't read 1 file: broken.jpg" in place of "4 unique of 4". The photo is still named. Nothing else of Dedup changes: which photos it hands to Rank, its cards and its number of groups. *Command line:* no change; it has its own count and the reason `unreadable`.
5. **A step that is ended by something that is no usual error gets a status that begins with "Error"** and names what ended it. Its `outcome` was `failed` already. Visible in God Mode, which quotes the status when it stops. *Command line:* no change.
6. **Another spelling of the same folder is the same folder.** The app compares folders by what they are, not by their text: with or without a separator at the end, through a link, and in another case where the system ignores case. So a Rank for `…/photos/` uses the Cull of `…/photos`, and a Cull for `…/photos/` replaces the ranking of `…/photos`. What the app remembers and answers keeps the spelling of the request, because the page compares those names as text. A result belongs to the folder that its name meant when the step started, so a link that points to another folder later is another folder. The request for the ranges of dates, which any page in the browser can send, compares only names and looks nothing up. *Command line:* no change. It does every step in one run.

**Not in this change:** the selected dates and the last lists of Cull and People after a reload; a folder that was only typed; a ranking that was replaced while a window stayed open; answers that arrive out of order; requests whose body is read in the old way; moving the page's Python into modules; a module for the search for improvements. No default, limit, measurement or version changes, and nothing in `decide`, `dedup` or `ranking`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `photo-analysis`:
  - New requirement: Rank builds on a Dedup only if it still fits (complete, for this folder, Cull's photos unchanged, and the same file type and RAW+JPG setting), and otherwise says to run Dedup again.
  - "Steps of the page name the photos they couldn't read" is modified: Dedup's count leaves those photos out. One new scenario.
- `step-control`:
  - "How a step ended" is modified: `failed` and a status that begins with "Error" also hold for a step that something other than a usual error ended. One new scenario.
  - New requirement: one folder under another spelling is the same folder, and the answers keep the spelling of the request.
- `finish-step`: new requirement: Rank and Finish say that the TOP N was made without the last Dedup, and why.
- `date-range`: "One range for all steps" is modified: it says when Rank builds on a Dedup. One new scenario.

## Impact

- **Code, the core:** `curator/pipeline.py` gets the table that says, for each field of `Settings`, which step's results it makes outdated, and one function that compares two settings for a step. `curator/folders.py` gets one function that says whether two names are the same folder. Nothing else in `curator/` changes, and `curator/cli.py` not at all.
- **Code, the page's Python** (`photo_curator.py`): `_blank` and the `_new_…` functions, `empty`, `start_step`, `_asked`, `_ending`, `_is_complete`, `_usable_dedup`, `range_from`, `_range_for`, `_outdate_dedup`, `finish_problem`, `ranking`, the five `run_…` functions, `api_ranges`, `api_progress` and `api_toggle_status`.
- **Code, the page** (`web/`): one more sentence in the line that says that a mark was changed.
- **API:** no path or method changes. What Rank and Finish show gets one field, `without_dedup`, a text that is empty if there is nothing to say. Two status texts change (items 4 and 5), and Rank's status has a new note (item 2).
- **Stored data:** none. The recorded settings are in memory, like the results they belong to, and are forgotten when the app closes. Nothing more is kept about faces.
- **Dependencies:** none added.
- **Documents:** `README.md` (Rank after another file type or pair setting), `AGENTS.md` (what the browser test runs), `ARCHITECTURE.md` (the index of decisions, how a step starts and ends). `SECURITY.md`: nothing.
- **Tests:** the last three expected failures, in `tests/test_earlier_results.py`, become passing tests, so no `xfail` is left. `tests/test_people_coverage_page.py::test_the_pair_setting_was_changed_after_dedup` expects what item 2 changes and is corrected. `tests/step_helpers.py::run_here` and `tests/benchmark.py` follow `empty`. New tests in `tests/test_settings.py`, `tests/test_earlier_results.py`, `tests/test_paths.py`, `tests/test_safety_and_errors.py`, `tests/test_start_and_end.py` and `tests/test_date_range_page.py`. The recorded shape of the ranking gets the new field, and `tests/browser_smoke.py` a scenario for it. The recorded results and the recorded measurements don't change.
