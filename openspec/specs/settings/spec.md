# settings Specification

## Purpose
Says what the user can set for Cull, Dedup, Rank, Finish and People, which default and which limits each setting has, that the page and the command line have the same ones, and what the page's server does with a value that is outside them.

## Requirements

### Requirement: Each setting has one default and one set of limits
Every setting SHALL have one default and one set of limits or allowed values, which the page's controls, the page's server and the command line all use. A control of the page SHALL NOT offer a value that the server refuses, and the server SHALL NOT accept a value that the command line refuses.

#### Scenario: The defaults
- **WHEN** the app was just started, or `run` gets no option for a setting
- **THEN** strictness is 1.0, adaptive thresholds and quality rescue are on, similarity is 0.80, all file types are used and both halves of a RAW+JPG pair are kept
- **AND** the weights are 30 for aesthetics, 22 for composition, 20 for technical quality, 16 for sharpness and 12 for colour, TOP N is 50, People Coverage is 0, which is off, and both kinds of suggestions are off
- **AND** how alike faces must be is what the model in use says

#### Scenario: The limits
- **WHEN** a setting is given to the page's server or to `run`
- **THEN** strictness can be from 0.6 to 1.6, similarity from 0.5 to 0.95, a weight a whole number from 0 to 50, TOP N a whole number from 1 to 500, and People Coverage a whole number from 0 to 10
- **AND** how alike faces must be can be within the limits of the model in use
- **AND** the file type can be `all`, `raw`, `jpg`, `heic` or `ext:` with a format that the app knows, and the pairs `both`, `raw` or `jpg`

#### Scenario: The page shows them
- **WHEN** the page is loaded and the app holds the defaults
- **THEN** each control shows its default, and each slider and number field has the limits of its setting

#### Scenario: Command line
- **WHEN** `python -m curator run` gets a TOP N of 500 and then of 501, or a strictness of 1.6 and then of 1.65
- **THEN** it accepts the first and refuses the second, as the page's server does with the same values

#### Scenario: Limits that don't follow the folder
- **WHEN** TOP N is 20, and 30 people were recognised in the folder
- **THEN** People Coverage can still be from 0 to 10

### Requirement: A value outside the limits is refused
The page's server SHALL refuse a request that starts a step, changes the selection or starts an export if one of its settings has a value outside its limits, or of another kind than a number, a switch or a name as the setting needs. The answer SHALL be HTTP 400 and JSON, with a reason (`error`) that names the setting and what it can be.

#### Scenario: TOP N
- **WHEN** a request has a TOP N of −1, of 100000 or of `"x"`
- **THEN** the answer is 400, and the reason says that TOP N must be a whole number from 1 to 500

#### Scenario: TOP N of an export
- **WHEN** a request asks to start an export with a TOP N of 501, of 2.9, of `"3"` or of `true`
- **THEN** the answer is 400 with the same reason, and nothing is exported

#### Scenario: A weight
- **WHEN** a request has a weight that is not a number, is not whole, or is outside 0 to 50
- **THEN** the answer is 400, and the reason names that weight

#### Scenario: Strictness
- **WHEN** a request asks to start Cull with a strictness of 99, of −3 or of 0
- **THEN** the answer is 400, and no Cull starts, also not with the default strictness

#### Scenario: File type
- **WHEN** a request asks to start Dedup or Rank with a file type that doesn't exist
- **THEN** the answer is 400, and the reason lists what the file type can be

#### Scenario: A switch
- **WHEN** a request has something else than true or false for adaptive thresholds, quality rescue or a kind of suggestions
- **THEN** the answer is 400

#### Scenario: People Coverage
- **WHEN** a request has a People Coverage of −1, of 11, of 2.5 or of `true`
- **THEN** the answer is 400, and the reason says that People Coverage must be a whole number from 0 to 10

#### Scenario: How alike
- **WHEN** a request has a value for how alike faces must be that is outside the limits of the model in use
- **THEN** the answer is 400 and names the limits, as before

#### Scenario: Command line
- **WHEN** `run` gets one of these values as an option
- **THEN** it stops with exit code 2 and its own message, as before

### Requirement: An invalid request changes nothing
A request that is refused because of a setting or the folder SHALL change nothing that the app holds: no setting, also not one that the same request names with a valid value, not the chosen folder, the recent folders, the last results or a running step.

#### Scenario: A valid value next to an invalid one
- **WHEN** a request changes the weight of sharpness to 50 and TOP N to 100000
- **THEN** the answer is 400, and the weight of sharpness is as before

#### Scenario: A request that is no object
- **WHEN** the JSON in a request that starts a step, changes the selection, removes or restores a photo, changes a tier, ignores faces, reads the dates or starts an export is a list, a text, a number or `null`, and not an object with names
- **THEN** the answer is 400 and JSON with a reason, and everything is as before

#### Scenario: A photo or a profile that is no text
- **WHEN** a request removes or restores a photo or changes its tier, and the path of the photo is a list or a number, or a request starts an export with a profile that is a list
- **THEN** the answer is 400 and JSON with a reason, and everything is as before

#### Scenario: A start
- **WHEN** a request asks to start Rank with a valid folder and a weight that is not a number
- **THEN** no Rank starts, and the chosen folder, the recent folders and the last ranking are as before

#### Scenario: Command line
- **WHEN** `run` refuses an option
- **THEN** it measures nothing and saves nothing, as before

### Requirement: A setting that a request doesn't name keeps its value
When a request names only some settings, the page's server SHALL keep the others as it holds them. This also holds for each weight by itself. A name that is no setting SHALL be ignored.

#### Scenario: Only TOP N
- **WHEN** the app holds strictness 1.3 and its own weights, and a request changes only TOP N
- **THEN** strictness and the weights are as before

#### Scenario: One weight
- **WHEN** the app holds a weight of 40 for colour, and a request changes only the weight of sharpness
- **THEN** the weight of colour is still 40

#### Scenario: The earlier names
- **WHEN** a request asks to start Cull with `opt` 1.3, the name that the strictness had in a request before
- **THEN** Cull runs with the strictness that the app holds, because that name is no setting any more

#### Scenario: Command line
- **WHEN** `run` gets only `--top`
- **THEN** every other setting has its default, because the command holds nothing between two runs

### Requirement: Every step takes the settings of its request
A request that starts a step SHALL set every setting that it names, whichever step it starts, and the step SHALL run with the settings that the app then holds. A start that is refused before the step counts as running SHALL leave the settings as they were. A start that is refused after that, because a model can't be loaded, SHALL leave the app with all settings of the request and with its folder as the chosen one. The settings of a running step SHALL NOT change.

#### Scenario: Cull with another TOP N
- **WHEN** a request starts Cull with strictness 1.3 and a TOP N of 20
- **THEN** Cull runs with strictness 1.3, and the app holds a TOP N of 20 for the next selection

#### Scenario: Rank without the settings of Cull
- **WHEN** the app holds strictness 1.3, and a request starts Rank and names no strictness
- **THEN** the app still holds strictness 1.3

#### Scenario: A search that is refused
- **WHEN** a request asks to look for improvements in a folder that isn't ranked, with other weights
- **THEN** the search is refused, and the weights are as before

#### Scenario: A missing model
- **WHEN** a request starts Rank with People Coverage, and the model can't be loaded
- **THEN** the start is refused as before, and the app holds People Coverage as switched on, as before
- **AND** it holds every other setting of that request too, such as another TOP N, and the last results are as before

#### Scenario: A change while a step runs
- **WHEN** Cull was started with strictness 1.3, and the strictness is changed to 0.7 while it runs
- **THEN** that Cull uses 1.3 to its end, and the app holds 0.7 for the next one

#### Scenario: Dates that can't be used
- **WHEN** a request starts Cull with a TOP N of 7 and a start of the dates that is no date
- **THEN** the start is refused, and TOP N, the chosen folder and the recent folders are as before

#### Scenario: Command line
- **WHEN** `python -m curator run` processes a folder while the app runs
- **THEN** the settings that the app holds don't change, and the command doesn't use them
