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
The command `run` SHALL offer the page's settings for the date range, strictness, adaptive thresholds, quality rescue, similarity, file type, RAW+JPG pairs, weights, TOP N, export profile and original file names, with the same defaults and the same limits, and SHALL apply the tiers that the user set by hand and the photos that the user included or removed on the page.

#### Scenario: Default settings
- **WHEN** the same folder is processed with God Mode and with `run`, both with default settings
- **THEN** both select the same photos in the same order

#### Scenario: Manual marks
- **WHEN** the user marked a photo blurry on the page and then uses `run` on that folder
- **THEN** the photo is not selected

#### Scenario: The same limits
- **WHEN** a value for strictness, similarity, a weight, TOP N, the file type or the RAW+JPG pairs is one that the page's controls can't be set to
- **THEN** `run` refuses it with exit code 2, before it opens any photo
- **AND** the page's server refuses the same value in a request

#### Scenario: Included and removed photos
- **WHEN** the user included one photo and removed another on the page, and then uses `run` on that folder
- **THEN** `run` selects the photos that God Mode selects, with the included photo and without the removed one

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

### Requirement: Run with People Coverage
The command `run` SHALL offer People Coverage, with the number of photos of each person, and how alike two faces must be, with the same limits and defaults as the page, and SHALL ignore the people whom the user ignored on the page. The result SHALL say how many people were found, how many are covered, how many are not, and how many are ignored, and with a number of 2 or more how many appear at least that often.

#### Scenario: Someone is not covered
- **WHEN** a run with People Coverage finishes and two people are not covered
- **THEN** the message and the JSON document say how many are not covered, and the exit code is the same as without People Coverage

#### Scenario: Same selection as the page
- **WHEN** the same folder is processed with God Mode and with `run`, both with People Coverage and the same settings
- **THEN** both select the same photos in the same order

#### Scenario: How alike without People Coverage
- **WHEN** the user sets how alike faces must be, but doesn't switch People Coverage on, or sets it to 0
- **THEN** the command stops at once, explains that the option has no effect alone, and the exit code is 2

#### Scenario: People ignored on the page
- **WHEN** the user ignored three of 15 people on the page and then uses `run` with People Coverage on that folder with the same settings
- **THEN** no photo is chosen for these three, and the result says that 15 people were found and three are ignored

#### Scenario: A number
- **WHEN** the user runs the command with `--people-coverage 3`, and 9 of 12 people appear at least 3 times
- **THEN** the selection is the one of the page with 3, and the message and the JSON document say that it is so for 9 people

#### Scenario: Without a number
- **WHEN** the option is the last one, or another option follows it
- **THEN** it means 2

#### Scenario: The folder directly after the option
- **WHEN** the user runs `run --people-coverage PHOTOS`
- **THEN** the command stops with exit code 2 before it measures anything, and says that `PHOTOS` is not a whole number from 0 to 10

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
The command `models remove crops` SHALL delete everything that was measured only for the suggestions in Finish, also how light faces are, and the model file for crops if an earlier version installed one, and nothing else. The included models SHALL stay. Accepted crops and brighter versions SHALL be kept.

#### Scenario: Remove
- **WHEN** the user runs the command after accepting crops and brighter versions
- **THEN** it says what was deleted, what the user accepted still applies, people recognition and its face data are kept, and suggestions can be used again

#### Scenario: Nothing to remove
- **WHEN** no suggestions were ever looked for
- **THEN** the command says so and ends with 0

### Requirement: Checking the models for suggestions
The command `doctor` SHALL report whether crop suggestions can be used, and whether suggestions for brighter faces can be used.

#### Scenario: Not installed
- **WHEN** nothing was installed besides the app, also no people recognition
- **THEN** both checks pass

#### Scenario: Damaged
- **WHEN** an included model file is missing, incomplete or was changed
- **THEN** each kind of suggestion that needs this file is shown as a warning with what to do about it, and the exit code is 0

#### Scenario: Only the model that finds bodies is damaged
- **WHEN** the included model file that finds bodies is damaged, and the one that finds faces is not
- **THEN** crop suggestions are shown as a warning, and the check for brighter faces passes

### Requirement: Brighter versions in run
The command `run` SHALL apply the brighter versions that the user accepted on the page when it exports. With the option for these suggestions, it SHALL also say which selected photos have one, without those that have an accepted one or that the user keeps as they are. It SHALL NOT accept a suggestion.

#### Scenario: Accepted on the page
- **WHEN** the user accepted a brighter version on the page and then exports that folder with `run` and WhatsApp HD
- **THEN** the exported photo is brighter, and the result says so for this photo

#### Scenario: Suggestions
- **WHEN** a run with the option selects seven photos that have a suggestion, and the user accepted none
- **THEN** the message and the JSON document say that there are seven, the JSON document says which photos they are, and no exported photo is brightened

#### Scenario: Kept as it is
- **WHEN** the user kept a photo as it is on the page, and a run with the option selects it
- **THEN** the result doesn't report a suggestion for it, and it is exported as it is

#### Scenario: Same suggestions as the page
- **WHEN** the same folder is processed on the page and with `run`, both with these suggestions and the same settings
- **THEN** the same photos have a suggestion

#### Scenario: Without the option
- **WHEN** the option is not given
- **THEN** nothing is measured for these suggestions, and accepted brighter versions still apply

#### Scenario: Damaged model
- **WHEN** the option is given and the included model file that finds faces is missing or damaged
- **THEN** the command stops before it measures any photo, says how to repair it, and the exit code is 1

### Requirement: Run searches only the selected photos
With an option for suggestions, the command `run` SHALL select the TOP N first, and then look for suggestions only in the selected photos.

#### Scenario: Fewer photos than in the folder
- **WHEN** a run with both options for suggestions selects 50 of 400 photos
- **THEN** only these 50 are searched for faces and for suggestions

#### Scenario: Together with People Coverage
- **WHEN** a run uses People Coverage and an option for suggestions
- **THEN** faces are looked for in all photos for People Coverage, and suggestions only in the selected photos

#### Scenario: Photo that can't be searched
- **WHEN** a run uses both options for suggestions, and a selected photo can't be searched for either
- **THEN** the command says so for each of them

### Requirement: Date range in run
The command `run` SHALL offer a start and an end for when the photos were taken, each as a date or as a date with a time. Either one SHALL be usable alone. A date without a time SHALL mean the whole day. The run SHALL skip photos outside the range and photos without a date.

#### Scenario: One day
- **WHEN** the user gives the same date as start and end
- **THEN** all photos of that day can be selected, and no others

#### Scenario: Only a start
- **WHEN** the user gives only a start with a time
- **THEN** all photos from that minute on can be selected

#### Scenario: Same selection as the page
- **WHEN** the same folder is processed with God Mode and with `run`, both with the same range and otherwise default settings
- **THEN** both select the same photos in the same order

#### Scenario: Result and record
- **WHEN** a run with a range finishes
- **THEN** the message says how many photos were outside the dates, and the JSON document and the record have the range

#### Scenario: Without the options
- **WHEN** neither is given
- **THEN** the run works on the whole folder, also on photos without a date

### Requirement: Wrong or empty date range in run
The command `run` SHALL refuse a date that it can't understand and a start after the end, before it opens any photo. If no photo is in the range, it SHALL say so and measure nothing.

#### Scenario: Not a date
- **WHEN** the user gives 2026-13-40 as the start
- **THEN** the command names the value and shows how to write a date, and the exit code is 2

#### Scenario: Start after the end
- **WHEN** the start is after the end
- **THEN** the command says so, and the exit code is 2

#### Scenario: Nothing in the range
- **WHEN** no photo in the folder was taken in the range
- **THEN** the message says so, no photo is measured, and the exit code is 1

### Requirement: Run says what the user decided
The message of `run` SHALL say how many of the selected photos the user included, how many photos the user removed, and how many included photos could not be selected, each only if there are any. The result SHALL say for every photo whether the user included or removed it.

#### Scenario: Decisions in the message
- **WHEN** a run selects two photos that the user included and leaves out one that the user removed
- **THEN** its message says that two photos were included and one was removed by the user

#### Scenario: No decisions
- **WHEN** the user decided nothing about the photos of the folder
- **THEN** the message says nothing about included or removed photos

#### Scenario: Included photo of another file type
- **WHEN** an included photo is not of the file type that the run asks for
- **THEN** the message says that one included photo could not be selected

### Requirement: Original file names in run
The command `run` SHALL have the option `--original-names`, which exports the photos under their original file names, as the switch in Finish does. Without `--output`, it SHALL change nothing.

#### Scenario: Exported with original names
- **WHEN** `run` exports with `--original-names`
- **THEN** no exported file name starts with the rank, and the record of the run says that the option was on

#### Scenario: Same name twice
- **WHEN** two selected photos would get the same name
- **THEN** the second one gets a number after its name, and the list "Good to know" says so
