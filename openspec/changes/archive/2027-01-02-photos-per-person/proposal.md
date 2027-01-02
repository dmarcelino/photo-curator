# Proposal

## Why

People Coverage is a switch. Switched on, it aims to show everyone twice, and nobody can choose another number. Someone who wants a few photos of each guest for a family album can't ask for three, and someone who only wants nobody to be forgotten can't ask for one and leave more places to the best photos.

## What Changes

Each item says what it means for `python -m curator run`.

1. **A number instead of a switch.** The checkbox in Rank becomes a slider, "Photos of each person", from 0 to 10. 0 is off and the default. 1 aims to show everyone once, 2 is exactly what the switch did, and a higher number goes on in the same way: one more photo of everyone after the other, as far as there are suitable photos and places. It is a minimum to aim for, so someone in many good photos can appear more often. *Command line:* `--people-coverage 3`. Without a number, the option means 2, as before.
2. **The limits are fixed.** They don't depend on TOP N or on how many people were found. *Command line:* the same limits.
3. **The app says what was reached**: besides how many people appear, how many of them appear as often as the user chose. *Command line:* the message and the JSON document say it too, as a number and never for whom.

**BREAKING**, for scripts and other programs:

- `run --people-coverage PHOTOS`, with the folder directly after the option, stops with exit code 2, because the folder is read as the number. `run PHOTOS --people-coverage` and `run --people-coverage --top 30 PHOTOS` work as before.
- In the JSON document and the saved record of `run`, `settings.people_coverage` is a whole number, and no longer `true` or `false`.
- A request to the page's server must give `people_coverage` as a whole number. `true` and `false` are refused. The page is the only client and changes with the app.

**Not in this change:** another number for single people, a maximum for how often someone appears, and keeping places free for the best scores.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `people-coverage`:
  - "Optional People Coverage" is modified: the user chooses a number, and 0 is off.
  - "Everyone twice if possible" becomes "Everyone as often as the user chose".
  - "Results don't reveal who is in a photo" is modified: one more number.
  - New requirement: saying how many people appear as often as chosen.
- `settings`: the default and the limits of People Coverage, and which values are refused.
- `command-line`: "Run with People Coverage" is modified: the option takes a number, and the result says how many people appear that often.

## Impact

- **Code, the core:** `curator/coverage.py` (the steps of the selection for any number, and what was reached), `curator/pipeline.py` (`Settings`, `SETTINGS`, `with_everyone()`, `run()`), `curator/cli.py` (the option, the message and the JSON document).
- **Code, the page:** `web/session.py` (`with_people()`, `who_appears()`), `web/static/page.js` (the slider, the line above the photos), and `web/static/page.css` if the slider needs it.
- **API:** the kind of `people_coverage` in requests and in `options`; two more fields in `coverage` of the ranking.
- **Stored data:** no new format. Nothing new is measured or saved about faces. Records of earlier runs keep `true` or `false`, and the app doesn't read them.
- **Dependencies:** none.
- **Documents:** `README.md`, `ARCHITECTURE.md` (the index of decisions). `SECURITY.md` names the numbers in the result of a run, so it gets the new one.
