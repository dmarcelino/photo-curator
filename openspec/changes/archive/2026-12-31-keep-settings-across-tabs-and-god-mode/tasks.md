# Tasks

No code is moved in this change. The fix is one commit that changes behaviour, and the spec is updated when the change is archived. The whole suite runs once, at the end (3.2). The demo uses generated photos only.

No test runs the page's script. Its change is therefore verified in two ways, named in each task: the checks of `tests/test_architecture.py` (the script parses, its addresses are routes, its ids exist), and by hand in the demo (`.venv/bin/python tests/demo.py`, which prints its address) in a browser with its network panel open. The pull request lists what was checked by hand.

## 1. See the defect before the fix (no change of the code)

- [x] 1.1 In the demo on the unchanged code: set strictness 1.3 in Cull and switch quality rescue off, open Dedup and set similarity 0.90, open Cull again, and note what the controls show. Then set strictness 1.3 again and start God Mode. Read the body of the requests to `/api/run/cull` and `/api/run/dedup` in the network panel, and note `opt`, `adaptive` and `rescue`. Verify by writing down, for each of the four settings, whether it was reset by the change of tab and by God Mode. Expected from reading the script: all four, in both cases
  - Seen, in headless Chromium driven by a script that is not in the repository. Each setting was set alone, on a newly loaded page:

    | Setting | Set to | Control after a change of tab | God Mode sent |
    |---|---|---|---|
    | Strictness | 1.3 | 1.00 | `opt` 1 |
    | Adaptive thresholds | off | on | `adaptive` true |
    | Quality rescue | off | on | `rescue` true |
    | Similarity | 0.90 | 0.80 | `opt` 0.8 |
- [x] 1.2 If a setting was not reset, say so in the pull request, and leave that setting out of the fix only if it already meets the spec's scenarios. Verify by repeating 1.1 for that setting alone
  - Not needed: all four were reset, in both cases

## 2. Change: the page keeps the four settings

- [x] 2.1 Add the four variables to the script, without a typed default (design, decisions 1 and 2). Leave the defaults in `settingsHTML` unchanged. Verify that `tests/test_cli.py::test_the_defaults_and_ranges_are_those_of_the_page` passes unchanged
- [x] 2.2 In `renderSettings`, after the panel of Cull or Dedup is drawn: give each variable of that step its control's value if it has none, and otherwise set the control and, for a slider, the label `optVal` from the variable (design, decision 2). Verified by hand in 2.5; nothing else protects this
- [x] 2.3 Let the controls write their variables: `oninput` of `opt` for the strictness in Cull and the similarity in Dedup, and an `onchange` for `cAdaptive` and for `cRescue` (design, decision 3). Verified by hand in 2.5; nothing else protects this
- [x] 2.4 Let `startStep` send the variables instead of reading the panel, with the same fields and the same values for the other steps as today (design, decision 4). Verify that `tests/test_architecture.py` passes: the script still parses, and its ids and addresses are known
- [x] 2.5 By hand in the demo, after restarting it: (a) set strictness 1.3 and switch both switches off in Cull, open Dedup, set similarity 0.90, open Rank, open Cull and Dedup again: the controls and both labels show these values; (b) start God Mode from the Rank tab: the request to `/api/run/cull` has `opt` 1.3, `adaptive` false and `rescue` false, the request to `/api/run/dedup` has `opt` 0.9, and each panel shows these values while its step runs; (c) Cull's result follows strictness 1.3: compare the counts of sharp, soft and blurry with a God Mode at the defaults. If no photo of the demo changes its tier between 1.0 and 1.3, the request in the network panel is the evidence, and the pull request says so; (d) reload the page and start God Mode without touching a setting: the requests have `opt` 1 and 0.8, and both switches true; (e) start Cull and Dedup with Start: each runs with what its panel shows; (f) the panel looks as before. Verify by listing (a) to (f) with what was seen in the pull request
  - Seen, with the same script as in 1.1:
    - (a) the controls and both labels show 1.30, off, off and 0.90, also when each setting is set alone
    - (b) Cull was sent `opt` 1.3, `adaptive` false, `rescue` false, and Dedup `opt` 0.9. The panels showed these values while the steps ran. God Mode ended in Finish with photos, also with crop suggestions on, when it runs Finish too
    - (c) with strictness 1.3 alone, God Mode's Cull has 3 photos as soft that are sharp at the defaults: 11 sharp, 4 soft and 2 blurry instead of 14, 1 and 2
    - (d) `opt` 1 and 0.8, both switches true
    - (e) each request had what the panel showed, also after another change
    - (f) pictures of both panels at the defaults are identical before and after the fix
    - Also: the settings stay after a start that is refused, with 409 because another window runs Cull, and with 400 (an answer that the script made up). The page reported no script error
- [x] 2.6 Commit the fix alone. Verify that the commit touches only `photo_curator.py`
- [x] 2.7 Keep the browser from restoring the four controls: `autocomplete="off"` on both sliders `opt`, on `cAdaptive` and on `cRescue` (design, decision 5), in a commit of its own. Verify by hand in the demo: set strictness 1.45 and quality rescue off in Cull, open `about:blank`, go back, and press Start: the request has what the panel and the label show. Then reload after the same settings: the panel and the request have the defaults
  - Seen in Chromium, as its headless shell and as the full browser without a window, driven by a script that is not in the repository:

    | Before going back | Cull's panel then, without the attribute | Sent | With the attribute: panel, label and request |
    |---|---|---|---|
    | Strictness 1.45, quality rescue off | 1.45 with the label 1.00, rescue off | `opt` 1, `rescue` true | the defaults |
    | Adaptive thresholds off | off | `adaptive` true | the defaults |
    | Similarity 0.65, Dedup open | strictness 0.65 with the label 1.00 | `opt` 1 | the defaults |
    | Three weights 44, Rank open | strictness 1.60 with the label 1.00, adaptive thresholds off | `opt` 1, `adaptive` true | the defaults |
  - A reload gave the defaults in the panel and in the request, before and after. The checks of 2.5 still hold, and the pictures of both panels are the same as before

## 3. Finish

- [x] 3.1 Check that `README.md` and `SECURITY.md` need no change: no user-visible text describes a reset, and no stored data is affected. Verify by searching both for the four settings and God Mode
- [x] 3.2 Run all tests once and the linter. Verify that both pass, and that no test file changed
- [x] 3.3 Write in the pull request whether 1.1 showed the defect before the fix, per setting, and the list of 2.5
  - Done when the pull request is opened, which is after the archiving. What it takes over is written in 1.1, 2.5 and 2.7
