# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Removing the model for crops
The command `models remove crops` SHALL delete everything that was measured only for the suggestions in Finish, also how light faces are, and the model file for crops if an earlier version installed one, and nothing else. The included models SHALL stay. Accepted crops and brighter versions SHALL be kept.

#### Scenario: Remove
- **WHEN** the user runs the command after accepting crops and brighter versions
- **THEN** it says what was deleted, what the user accepted still applies, people recognition and its face data are kept, and suggestions can be used again

#### Scenario: Nothing to remove
- **WHEN** no suggestions were ever looked for
- **THEN** the command says so and ends with 0
