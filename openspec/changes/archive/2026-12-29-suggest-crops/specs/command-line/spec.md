# Spec Delta

## ADDED Requirements

### Requirement: Crops in run
The command `run` SHALL apply the crops that the user accepted on the page when it exports. With the option for suggestions, it SHALL also say which selected photos have a suggestion that was not accepted. It SHALL NOT accept a suggestion.

#### Scenario: Accepted on the page
- **WHEN** the user accepted a crop on the page and then exports that folder with `run` and WhatsApp HD
- **THEN** the exported photo is cropped, and the result says so for this photo

#### Scenario: Suggestions
- **WHEN** a run with the option for suggestions selects five photos that have a suggestion, and the user accepted none
- **THEN** the message and the JSON document say that there are five, the JSON document says which photos they are, and no exported photo is cropped

#### Scenario: Without the option
- **WHEN** the option is not given
- **THEN** nothing is measured for suggestions, and accepted crops still apply

#### Scenario: Model is not installed
- **WHEN** the option is given and a model file that suggestions need is missing or damaged
- **THEN** the command stops before it measures any photo, names the command that installs it, and the exit code is 1

### Requirement: Installing the model for crops
The command `models install crops` SHALL install the model that finds bodies under the same rules as `models install people`. If people recognition is not installed, it SHALL say that suggestions need it too, and name the command for it.

#### Scenario: First installation
- **WHEN** the user runs the command with people recognition installed
- **THEN** it says what it downloads, from where, how large it is and under which licence, and suggestions work without another step

#### Scenario: Without people recognition
- **WHEN** people recognition is not installed
- **THEN** the model is installed, the message names the command that is still needed, and the exit code is 0

#### Scenario: Unexpected file
- **WHEN** the downloaded file differs from the expected one
- **THEN** it is not installed, the message names the file, and the exit code is 1

### Requirement: Removing the model for crops
The command `models remove crops` SHALL delete the model that finds bodies and everything that was measured with it, and nothing else. Accepted crops SHALL be kept.

#### Scenario: Remove
- **WHEN** the user runs the command after accepting crops
- **THEN** it says what was deleted, the accepted crops still apply, and people recognition still works

#### Scenario: Nothing to remove
- **WHEN** the model was never installed or used
- **THEN** the command says so and ends with 0

### Requirement: Checking the model for crops
The command `doctor` SHALL report whether crop suggestions can be used, as an optional feature.

#### Scenario: Not installed
- **WHEN** the model that finds bodies is not installed
- **THEN** the check passes, says that this is optional, and names the command that installs it

#### Scenario: Damaged
- **WHEN** its file is incomplete or was changed
- **THEN** this is shown as a warning with what to do about it, and the exit code is 0
