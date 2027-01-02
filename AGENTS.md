# AGENTS.md

Photo Curator selects the best photos of a folder and exports them: locally, offline and for one user. A page in the browser and a command line share one core. The steps are Cull (sort out blurry photos), Dedup (group similar ones), Rank (score them and select the best) and Finish (improve and export).

## Rules
- Never claim more than is true.
- Public repo: no secrets, tokens, hostnames, internal URLs or personal paths in code, fixtures, docs or commit messages. Machine-specific settings, such as `PHOTOCURATOR_DATA`, go in `.env.local`, which git ignores. The app doesn't read that file: load it in your shell.
- No personal information: names, email addresses, phone numbers or addresses. That includes photos and their metadata, such as GPS locations: tests generate their own photos. Allowed are copyright and author credits, and the commit author's name with a GitHub `noreply` address.
- Never write to the photo folder: no file, no change, no move.
- Never let the app contact another computer. The one exception is `install()` in `curator/models.py`, and only after the user asked for it.
- Never apply a suggestion, such as a crop or a brighter version, that the user has not accepted.

## Map
- The front end, for what the user sees in the browser, called "the page", is in `web/`. `photo_curator.py` only starts it:
  - Its markup is in `web/templates/page.html`, its styles in `web/static/page.css`, its script in `web/static/page.js`.
  - Its Python: `web/app.py` (the routes, and the only module that knows Flask), `web/steps.py` (starting and ending a step, and its work in a thread, `run_…`), `web/session.py` (what the app remembers while it runs, `state`, and the rules about it), `web/pictures.py` (thumbnails and previews), `web/system.py` (folder dialog, camera cards, recent folders).
- `curator/`: the core. Knows neither Flask nor the page. Its levels are in `ARCHITECTURE.md`.
  - Steps and settings: `pipeline.py`. Crops and brighter versions, as a list of what can be suggested, and the search for them: `improvements.py`. The command line: `cli.py`.
  - Deciding: `decide.py` (sharp, soft or blurry; the selection), `coverage.py`, `people.py`, `crops.py`, `brighter.py`.
  - Measuring: `measure.py` (the saved steps), with `sharpness.py`, `dedup.py` (also groups the photos) and `ranking.py`; `faces.py` and `bodies.py` (the models); `dates.py`.
  - Files and data: `images.py` (decoding), `export.py`, `folders.py`, `paths.py` (the app's own places), `store.py` (saved data), `models.py` (model files), `workers.py` (threads).
- `tests/` (the rules for imports, levels and the page are in `tests/test_architecture.py`), `packaging/` (the bundles for macOS, Windows and Linux), `docs/` (the website).

## Where things go
- A rule that decides from values: in one of the deciding modules. It gets the values as arguments, and opens no file and no database.
- A new measurement: a step in `curator/measure.py`, which can call a formula in another module, such as `sharpness.py`. Its version is in `VERSIONS` there. If it needs a model, or what a model found: in `curator/faces.py` or `curator/bodies.py`, with its version in the same file. Neither needs a new data format.
- What a step does: in `Analysis` in `curator/pipeline.py`, so that the page and the command line do the same. A new setting is a field of `Settings` and a line of `SETTINGS` there: the page, the command line and the checks of a request take its default and limits from there.
- A new kind of improvement, next to crops and brighter versions: in `KINDS` in `curator/improvements.py`, with the models that it needs. How its photos are measured goes in `Analysis`, and its rules in a deciding module. `tests/test_improvements.py` goes over the list and finds most places that you forgot.
- A route: in `web/app.py`. It only checks the request, calls and answers. A rule that it needs goes in `curator/`, or in `web/session.py` if it is about what the app remembers, such as what a step can build on. What a step of the page does in its thread, and what it says meanwhile, goes in `web/steps.py`.

## Commands
They need a `.venv` with `requirements.txt` installed, and those for the tests and the linter also need `uv`. `requirements-dev.txt` says how to run the tests without it. The demo has its own photos and data. `run`, and the page started with `photo_curator.py`, save to the real data folder unless `PHOTOCURATOR_DATA` names another one.

```sh
# one test file
uv run --no-project --python .venv/bin/python --with pytest==9.2.0 python -m pytest -q tests/test_decide.py
# all tests, in several processes. Without the last two options they run one after another (a few minutes)
uv run --no-project --python .venv/bin/python --with pytest==9.2.0 --with pytest-xdist==3.9.0 python -m pytest -q -n auto --dist worksteal
# the page in a browser: the file says how to install it. Without -k, all scenarios
uv run --no-project --python .venv/bin/python --with pytest==9.2.0 --with-requirements requirements-browser.txt python -m pytest -q tests/browser_smoke.py -k god_mode
# the linter
uv run --no-project --with ruff==0.17.8 ruff check
# the command line: lists the best photos of the folder PHOTOS
.venv/bin/python -m curator run PHOTOS
# the demo: the page with generated photos and prepared models. It prints its address
.venv/bin/python tests/demo.py
```

`tests/browser_smoke.py` runs the page's script in Chromium: the settings and God Mode up to an accepted crop and the export, a reload after that and one while a step runs, a photo that is included and an export with its original names, the order by date in Finish and People, the number of photos of each person, a second start, a setting that changes during God Mode, a step that fails, a start without an answer, a Stop before the answer, lost answers, small pictures that are cut off, a lost connection, an answer that arrives slowly or stops, a Stop that doesn't reach the app, a tier that is saved after another step was opened, a file type that the photos don't have, and changes that another window makes or that fail. The normal tests don't include it and only check the script's syntax, addresses and ids. List the names for `-k` with `grep '^def test_' tests/browser_smoke.py`.

## Traps
- The app needs Python 3.14, which all bundles have inside. To update it, also for a security release, see `PYTHON_VERSION` in `packaging/build.py`.
- Cull and Dedup measure sharpness differently on purpose. If a measurement gives other values for the same photo, also because of a new library version, raise its version. Otherwise old and new values are mixed. For `CURRENT` in `curator/faces.py`, a new version also makes every face that the user ignored count again, and the app doesn't say so.
- All steps start in `start_step()` and end in `_ending()`. But each one checks `cancel` and sets `complete` itself: if you fix a bug there in one, check the others.
- A new data format upgrades the saved data as soon as the app opens it. Set `PHOTOCURATOR_DATA` on such a branch, or your real data is upgraded.

## Done means
1. While working, run only the test files for what you changed and for behaviour that the change could break, plus `tests/test_architecture.py` and the linter. Run all tests once, at the end, on the latest commit, with the parallel command: CI doesn't test pull requests on macOS.
2. After a change of the page, run only the scenarios of `tests/browser_smoke.py` that cover it, with `-k`. Try what none of them covers in the demo, and say what you checked. CI runs all of them on every pull request, but that check isn't required for merging yet, so read its result. Without a pull request, run all of them once, at the end.
3. Say which tests you ran, and which browser scenarios are left to CI. The work is done when CI passes, not when the pull request is open. If CI fails, run only the failing test locally.
4. If behaviour changed, the spec in `openspec/specs/` says so. `README.md` and `SECURITY.md` change only if users or stored data are affected.
5. Moving code, changing behaviour and adding something are separate commits.

## Documents
- `ARCHITECTURE.md`: decisions that still hold, terms, the files of the page, how a step starts and ends, and the levels of `curator/`.
- `openspec/specs/`: what the app does. `README.md`: the manual for users. `SECURITY.md`: threats, what is stored, and how to delete it. `openspec/changes/archive/`: history. A later change may have replaced what an earlier one says.

<!-- groma:start -->
<!-- groma-instructions-version: 2.0.0 -->
## Architecture map (Groma)

This map covers the project's parts, files, connections, and flows. It can be incomplete or out of date; then the code is right.

- Before searching code for structure, flows, or where changes go, use a separate shell call to run alone (no pipe or chain): `groma view --plain`.
- That starts at the top level; open any listed system, container, group, part, or flow with `groma view <id> --plain`.
- See a file's part and connections with `groma view <path> --plain`.
- Skip it for local edits in known files or unrelated work.
- Change `.groma/` only with the `groma` CLI (see `groma agent-instructions`).
<!-- groma:end -->

