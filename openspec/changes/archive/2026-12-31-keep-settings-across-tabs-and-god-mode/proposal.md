# Proposal

## Why

On the page, Cull has three settings (strictness, adaptive thresholds, quality rescue) and Dedup has one of its own besides the RAW+JPG pairs (the similarity threshold). The page keeps these four only in the controls of the settings panel, and it draws the panel anew, with the defaults, each time a step is opened. So, from reading the script:

- A user who sets strictness 1.3, looks at another tab and comes back finds 1.00 again. The same holds for the two switches and for the similarity.
- God Mode opens each step before it starts it, also Cull when Cull is already open. So God Mode always runs Cull and Dedup with the defaults, whatever the user set. The panel shows the defaults while it runs, but nothing says that the user's values were dropped.

The RAW+JPG pairs, TOP N, the weights, People Coverage, the suggestions and how alike faces must be don't have this defect: the script keeps them in variables and sets the controls from them.

No requirement says today which values a step runs with after a change of tab or in God Mode. This change adds one, and makes the page meet it.

In the demo, a browser showed the defect for each of the four settings, after a change of tab and in God Mode (tasks, 1.1).

## What Changes

- **The four settings stay as the user set them** when another step is opened and when the user comes back: strictness, adaptive thresholds and quality rescue in Cull, and the similarity threshold in Dedup. The controls show these values.
- **God Mode runs Cull and Dedup with these values**, also when the user set the similarity in Dedup first and then started God Mode from another tab.
- **A step started with Start** runs with what its panel shows, as today. The difference is that the panel now shows the user's values after a change of tab.
- Not changed: the defaults (strictness 1.0, both switches on, similarity 0.80), the ranges, and what the panel looks like. The values still last only as long as the page is open: a page that is loaded again starts with the defaults.
- **Going back to the page in the browser's history** shows the defaults too, when the browser loads the page again. Before, the browser could put earlier values into Cull's controls, also those of another control.
- Not changed: what the page sends. `/api/run/<step>` gets the same fields as today, with the user's values in them.
- The command line is not affected. `run` takes these four settings from its own options (`--strictness`, `--no-adaptive`, `--no-rescue`, `--similarity`) and never from the page.

## Capabilities

### New Capabilities

None.

### Modified Capabilities
- `step-control`: a new requirement says that a step which the page starts runs with the settings that the user set on the page, also after a change of tab and in God Mode.

## Impact

- **Code, the page's script** (the string `HTML` in `photo_curator.py`): `renderSettings` and `startStep`, four new variables, and a comment in `refuseStep`. `settingsHTML` keeps the literal defaults, and its four controls get `autocomplete="off"`.
- **Code, the page's Python and the core** (`curator/`): no change.
- **API**: no change of a path, a method or a field.
- **Both front ends**: with the same settings, the page and `run` select the same photos, as before. What changes is that God Mode on the page can now be compared with `run` for other values than the defaults, because it really uses them.
- **Tests**: none changes. No test runs the page's script, so the change is verified by hand in the demo (tasks). `tests/test_cli.py::test_the_defaults_and_ranges_are_those_of_the_page` reads the defaults from the markup of the controls and has to pass unchanged.
- **Saved data**: none. Nothing new is saved, and nothing about faces.
- **Documents**: `README.md` and `SECURITY.md` don't change: the manual already describes the settings as the user's, and no stored data is affected.
