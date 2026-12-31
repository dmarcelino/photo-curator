# Design

## Context

The page's script is in the string `HTML` in `photo_curator.py`. What matters here:

- `settingsHTML(step)` returns the markup of a step's settings. For Cull: the slider `opt` (`value="1.0"`), its label `optVal`, and the checkboxes `cAdaptive` and `cRescue`, both `checked`. For Dedup: a slider that is also called `opt` (`value="0.8"`), its label `optVal`, and the select `pairMode`.
- `renderSettings()` replaces the content of the panel with that markup. After drawing, it sets the controls of the settings that the script keeps in variables: `pairMode`, `topn`, `peopleCoverage`, `suggestCrops`, `suggestBrighter`; `alike` is written into the markup. For `opt`, `cAdaptive` and `cRescue` it sets nothing, so they have the values of the markup.
- `activateStep(step)` calls `renderSettings()`. Every click on a tab calls `activateStep`, and so does `godRun` before each of its steps, also for the step that is open already.
- `startStep(step)` reads `opt`, `cAdaptive` and `cRescue` from the panel and sends them as `opt`, `adaptive` and `rescue`.

So the four values exist only in the controls, and each drawing replaces the controls. A comment in `refuseStep` already says that `activateStep()` "resets the settings of the step".

## Goals / Non-Goals

**Goals:**
- The four values survive a drawing of the panel, so that a change of tab and God Mode keep them.
- The smallest change that does this, in the way the script already keeps `pairMode` and `topn`.

**Non-Goals:**
- One object for all settings of the page. That is a later change of its own.
- Keeping the values over a reload of the page, or saving them.
- Sending other fields, or checking the values in the app. The request stays as it is.
- Any change of the panel's look, the defaults or the ranges.
- Simplifying `refuseStep`, which avoids `activateStep()` because of the reset. What it does stays as it is. Only its comment changes, because `activateStep()` doesn't reset the settings any more.

## Decisions

### 1. Four variables, one per setting

The script gets four variables next to the ones it has for the other settings: the strictness, adaptive thresholds, quality rescue and the similarity. The strictness and the similarity need separate variables although both controls have the id `opt`, because they are different settings with different ranges.

Alternative: one object for all settings, also those that have variables today. Rejected here: it touches every reader of `pairMode`, `topn` and the others, and is planned as its own change.

### 2. The defaults stay in the markup, and each variable takes its first value from its control

`settingsHTML` keeps `value="1.0"`, `value="0.8"` and `checked`. The variables start without a value. After `renderSettings()` has drawn the panel of Cull or Dedup, it handles each of that step's controls in the same way:

- if the variable has no value yet, it takes the control's value;
- otherwise the control is set from the variable, and for the two sliders the label `optVal` is written from it too, in the format that `oninput` uses (two decimals).

Reason: `tests/test_cli.py::test_the_defaults_and_ranges_are_those_of_the_page` reads the defaults from the markup of the controls and compares them with the defaults of the command line. A typed default for a variable would be one more place for the same number, which that test doesn't read.

Alternative: write the variables into the markup, as `alike` is (`value="${alike}"`). Rejected: the test's pattern expects a literal number in the markup.

### 3. A control writes its variable when it changes

The `oninput` of `opt` also writes the variable of the open step (Cull: strictness; Dedup: similarity). The two checkboxes get an `onchange` that writes theirs. This is the pattern of `pairMode`.

### 4. `startStep` reads the variables

`startStep` sends the strictness as `opt` for Cull and the similarity as `opt` for Dedup, and `adaptive` and `rescue` from their variables. For the other steps it sends what it sends today (`opt` 0, both switches true), so that no request changes its fields or, for these steps, its values.

The variables always have a value when they are needed: the page draws Cull's panel when it loads, and a Dedup can only be started from its open panel (Start) or right after `activateStep('dedup')` (God Mode). So `startStep` needs no value of its own for a variable that has none, which would be one more place for a default.

### 5. The browser doesn't restore these controls

After going back to a page or reloading it, a browser can put the values from before into the controls. It does so after the script has run, and without an `input` or `change` event. Then the panel would show values that the variables don't have, and Start would send others than those shown. Chromium does this after going back in the history. It pairs the values with the controls by their type and order, so a weight of Rank became the strictness of Cull.

So the slider `opt` in both panels, `cAdaptive` and `cRescue` have `autocomplete="off"`. The browser then neither saves nor restores them, and a page that is loaded again, also by going back, starts with the defaults. It is behind `value="…"` and `checked`, because the test in decision 2 reads the attributes before it. A browser that keeps the whole page in memory while the user is away keeps the variables too, so there the user's values stay.

That the attribute works was seen in Chromium. The public sources of Firefox and WebKit (Safari) also leave out a control with this attribute when they save the values; neither was tried.

Alternatives, both on the event `pageshow`:
- Take the controls into the variables again. Rejected: the restored value can be that of another control.
- Draw the panel again. Rejected: it also runs when the page comes back from memory, where it would clear the line with the used dates and a date that is typed only in part.

### 6. No change in the app or the core

`_asked` in `photo_curator.py` reads `opt`, `adaptive` and `rescue` as before. `curator/` is not touched.

### Earlier decisions that this replaces

None. No archived change decided that the settings are reset, and the index of decisions in `ARCHITECTURE.md` has no entry about them, so it needs no update.

### What it means for the two front ends

- **The page**: Cull and Dedup run with what the user set, in God Mode too.
- **The command line**: nothing. `run` builds its settings from its options. With the same values on both sides, both select the same photos, as before.

## Risks / Trade-offs

- [No test runs the page's script, so nothing protects the fix from a later change] → It is verified by hand in the demo, and the tasks say exactly how. A browser test of the main path is planned as a separate change and can then cover it.
- [The two sliders share the id `opt`, so the handler could write the wrong variable] → The handler decides by the open step, as the label already does, and the check by hand sets both values to something other than their defaults.
- [The label `optVal` could show the default while the slider shows the user's value] → The label is written wherever the control is set (decision 2), and the check by hand looks at both.
- [A new control could be restored by the browser in the same way] → A comment at `settingsHTML` says why the attribute is there.
- [A page that joins a step which another window started shows its own values, not those the step runs with] → As today for every other setting; not part of this change.

## Migration Plan

None. Nothing is saved, and no answer or request changes its fields. Going back is reverting the commit.

## Open Questions

None.
