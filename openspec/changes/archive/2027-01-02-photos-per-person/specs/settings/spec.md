# Spec Delta

## MODIFIED Requirements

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
