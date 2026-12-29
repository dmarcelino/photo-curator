# Spec Delta

## MODIFIED Requirements

### Requirement: Checking the installation
The command `doctor` SHALL report the app and Python versions, whether RAW and HEIC photos can be read, whether the data folder can be used, and whether people recognition is installed. It SHALL NOT open any photo of the user.

#### Scenario: Everything works
- **WHEN** all checks pass
- **THEN** each check is listed as passed and the exit code is 0

#### Scenario: RAW support is missing
- **WHEN** RAW photos can't be read on this computer
- **THEN** this is shown as a warning with what to do about it, and the exit code is 0

#### Scenario: Data folder can't be used
- **WHEN** the data folder can't be written to
- **THEN** the check fails, names the folder, and the exit code is 1

#### Scenario: People recognition is not installed
- **WHEN** people recognition is not installed
- **THEN** the check passes, says that this is optional, and names the command that installs it

#### Scenario: People recognition is damaged
- **WHEN** its installed model file is incomplete or was changed
- **THEN** this is shown as a warning with what to do about it, and the exit code is 0

### Requirement: Installing people recognition
The command `models install people` SHALL say what it downloads, from where, how large it is and under which licences, and then install what people recognition needs besides the included models, without asking anything. It SHALL install only files that are exactly the expected ones.

#### Scenario: First installation
- **WHEN** the user runs the command with a network connection
- **THEN** the file is installed in the app's data folder, and People works without another step

#### Scenario: Already installed
- **WHEN** the correct file is already installed
- **THEN** the command says so, downloads nothing and ends with 0

#### Scenario: Unexpected file
- **WHEN** a downloaded file differs from the expected one
- **THEN** it is not installed, the message names the file, and the exit code is 1

#### Scenario: No network or interrupted
- **WHEN** the download fails or the user interrupts it
- **THEN** no incomplete file is used later, and the message says how to try again

#### Scenario: Files from a folder
- **WHEN** the user gives a folder that contains the model file
- **THEN** it is checked and installed from there without a network connection

### Requirement: Removing people recognition
The command `models remove people` SHALL delete the installed model files, all saved face data, including which faces are ignored and what was saved about faces for crops, and the face thumbnails, and nothing else.

#### Scenario: Remove
- **WHEN** the user runs the command after using People
- **THEN** it says what was deleted, the tiers set by hand and other measurements are kept, and the exit code is 0

#### Scenario: Included models
- **WHEN** the user runs the command
- **THEN** the models that are part of the app stay, and suggestions for crops still work

#### Scenario: Nothing to remove
- **WHEN** people recognition was never installed or used
- **THEN** the command says so and ends with 0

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
- **WHEN** the option is given and an included model file is missing or damaged
- **THEN** the command stops before it measures any photo, says how to repair it, and the exit code is 1

### Requirement: Removing the model for crops
The command `models remove crops` SHALL delete everything that was measured only for crops, and the model file for crops if an earlier version installed one, and nothing else. The included models SHALL stay. Accepted crops SHALL be kept.

#### Scenario: Remove
- **WHEN** the user runs the command after accepting crops
- **THEN** it says what was deleted, the accepted crops still apply, people recognition and its face data are kept, and suggestions can be used again

#### Scenario: Nothing to remove
- **WHEN** crops were never looked for
- **THEN** the command says so and ends with 0

### Requirement: Checking the model for crops
The command `doctor` SHALL report whether crop suggestions can be used.

#### Scenario: Not installed
- **WHEN** nothing was installed besides the app, also no people recognition
- **THEN** the check passes

#### Scenario: Damaged
- **WHEN** an included model file is missing, incomplete or was changed
- **THEN** this is shown as a warning with what to do about it, and the exit code is 0

## REMOVED Requirements

### Requirement: Installing the model for crops
**Reason**: The models that suggestions need are part of the app.
**Migration**: None. Suggestions work without the command.
