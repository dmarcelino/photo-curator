# command-line Specification

## Purpose

Lets users and scripts process a photo folder from a terminal, unattended and with the same results as the page.

## Requirements

### Requirement: Unattended run
The command `run` SHALL cull, dedup and rank a photo folder and select the TOP N, without a browser and without asking anything.

#### Scenario: Run without an output folder
- **WHEN** the user runs the command with only a photo folder
- **THEN** it lists the selected photos in order with their scores, and exports nothing

#### Scenario: Run with an output folder
- **WHEN** the user also gives an output folder
- **THEN** the selected photos are exported there under the same rules as an export from the page, and the result names the new folder

#### Scenario: Default export
- **WHEN** an output folder is given without an export profile
- **THEN** the WhatsApp HD profile is used

### Requirement: Same settings and results as the page
The command `run` SHALL offer the page's settings for strictness, adaptive thresholds, quality rescue, similarity, file type, RAW+JPG pairs, weights, TOP N and export profile, with the same defaults, and SHALL apply the tiers that the user set by hand.

#### Scenario: Default settings
- **WHEN** the same folder is processed with God Mode and with `run`, both with default settings
- **THEN** both select the same photos in the same order

#### Scenario: Manual marks
- **WHEN** the user marked a photo blurry on the page and then uses `run` on that folder
- **THEN** the photo is not selected

### Requirement: Refusals before the work starts
The command `run` SHALL check its options, the photo folder and the output folder before it measures any photo. With People Coverage, it SHALL also check that people recognition can be used.

#### Scenario: Output folder inside the photo folder
- **WHEN** the output folder is the photo folder or lies inside it
- **THEN** the command stops at once, explains why, and writes nothing

#### Scenario: Photo folder that doesn't exist
- **WHEN** the photo folder doesn't exist
- **THEN** the command stops at once and names the folder

#### Scenario: People recognition is not installed
- **WHEN** the user runs the command with People Coverage and the model files are missing or damaged
- **THEN** the command stops at once, names the command that installs them, and the exit code is 1

### Requirement: Output for scripts
With the option `--json`, a command SHALL write one JSON document with its complete result to the standard output. Progress and messages SHALL always go to the standard error output.

#### Scenario: Result as JSON
- **WHEN** a script runs the command with `--json` and reads the standard output
- **THEN** it gets only valid JSON, with the settings, the counts, the decision for every photo, and the export result if there is one

#### Scenario: File names with special characters
- **WHEN** a photo's name contains accents or control characters
- **THEN** the JSON has the exact name, and the readable list can't change the terminal's behaviour

### Requirement: Exit codes
Commands SHALL end with 0 when everything succeeded, 1 when they failed, 2 when they were used incorrectly, 3 when they finished but some photos could not be processed, and 130 when the user interrupted them.

#### Scenario: One unreadable photo
- **WHEN** a run finishes and one photo could not be read or exported
- **THEN** the exit code is 3, and the output names the photo and the reason

#### Scenario: Nothing to select
- **WHEN** the folder contains no photos that can be selected
- **THEN** the exit code is 1 and the message says so

### Requirement: Interrupting a run
When the user presses Ctrl-C, the command `run` SHALL stop after the current photo and keep everything it has finished.

#### Scenario: Ctrl-C during the analysis
- **WHEN** the user presses Ctrl-C while photos are being measured
- **THEN** the command stops, says that running it again continues from there, and exports nothing

#### Scenario: Ctrl-C during the export
- **WHEN** the user presses Ctrl-C during the export
- **THEN** the finished photos stay in the export folder and no incomplete photo is left

### Requirement: Run records
The app SHALL save for every `run` its settings, start and end time, outcome and the decision for every photo.

#### Scenario: Finished run
- **WHEN** a run ends in any way other than the app being killed
- **THEN** its record has the settings that were really used and how it ended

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
- **WHEN** the model files are not installed
- **THEN** the check passes, says that this is optional, and names the command that installs them

#### Scenario: People recognition is damaged
- **WHEN** a model file is incomplete or was changed
- **THEN** this is shown as a warning with what to do about it, and the exit code is 0

### Requirement: Installing people recognition
The command `models install people` SHALL say what it downloads, from where, how large it is and under which licences, and then install the model files without asking anything. It SHALL install only files that are exactly the expected ones.

#### Scenario: First installation
- **WHEN** the user runs the command with a network connection
- **THEN** the files are installed in the app's data folder, and People works without another step

#### Scenario: Already installed
- **WHEN** the correct files are already installed
- **THEN** the command says so, downloads nothing and ends with 0

#### Scenario: Unexpected file
- **WHEN** a downloaded file differs from the expected one
- **THEN** it is not installed, the message names the file, and the exit code is 1

#### Scenario: No network or interrupted
- **WHEN** the download fails or the user interrupts it
- **THEN** no incomplete file is used later, and the message says how to try again

#### Scenario: Files from a folder
- **WHEN** the user gives a folder that contains the model files
- **THEN** they are checked and installed from there without a network connection

### Requirement: Removing people recognition
The command `models remove people` SHALL delete the model files, all saved face data, including which faces are ignored, and the face thumbnails, and nothing else.

#### Scenario: Remove
- **WHEN** the user runs the command after using People
- **THEN** it says what was deleted, the tiers set by hand and other measurements are kept, and the exit code is 0

#### Scenario: Nothing to remove
- **WHEN** people recognition was never installed or used
- **THEN** the command says so and ends with 0

### Requirement: Run with People Coverage
The command `run` SHALL offer People Coverage and how alike two faces must be, with the same limits and defaults as the page, and SHALL ignore the people whom the user ignored on the page. The result SHALL say how many people were found, how many are covered, how many are not, and how many are ignored.

#### Scenario: Someone is not covered
- **WHEN** a run with People Coverage finishes and two people are not covered
- **THEN** the message and the JSON document say how many are not covered, and the exit code is the same as without People Coverage

#### Scenario: Same selection as the page
- **WHEN** the same folder is processed with God Mode and with `run`, both with People Coverage and the same settings
- **THEN** both select the same photos in the same order

#### Scenario: How alike without People Coverage
- **WHEN** the user sets how alike faces must be, but doesn't switch People Coverage on
- **THEN** the command stops at once, explains that the option has no effect alone, and the exit code is 2

#### Scenario: People ignored on the page
- **WHEN** the user ignored three of 15 people on the page and then uses `run` with People Coverage on that folder with the same settings
- **THEN** no photo is chosen for these three, and the result says that 15 people were found and three are ignored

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
