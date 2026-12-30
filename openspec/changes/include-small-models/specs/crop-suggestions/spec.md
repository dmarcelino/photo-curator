# Spec Delta

## MODIFIED Requirements

### Requirement: Optional crop suggestions
The app SHALL suggest crops only if the user switches this on in Finish or in `run`. It SHALL be off by default. Suggestions SHALL need no installation. They SHALL NOT change any tier, group, score or the selection.

#### Scenario: Switched off
- **WHEN** the user ranks a folder and opens Finish without switching suggestions on
- **THEN** no photo has a suggestion, and nothing is measured for suggestions

#### Scenario: Same selection
- **WHEN** the same folder is ranked and finished with and without suggestions, and the other settings are the same
- **THEN** the TOP N is the same

#### Scenario: Without people recognition
- **WHEN** people recognition is not installed and the user switches suggestions on
- **THEN** the suggestions are the same as with people recognition

#### Scenario: Model is not installed
- **WHEN** the user switches suggestions on and an included model file is missing or damaged
- **THEN** the page says so and how to repair it, and everything else works

## ADDED Requirements

### Requirement: Suggestions don't describe faces
Looking for crops SHALL save where faces are in a photo, but not the description that is used to recognise a person. It SHALL use the faces that People or People Coverage already found, instead of looking for them again.

#### Scenario: Only suggestions are used
- **WHEN** the user looks for crops in a folder and never uses People or People Coverage
- **THEN** the saved data has no description of any face

#### Scenario: After People
- **WHEN** People has finished for a folder and the user then looks for crops
- **THEN** no photo is searched for faces again

#### Scenario: Second search
- **WHEN** the user looks for crops again in an unchanged folder after a restart
- **THEN** no photo is decoded for finding faces or bodies, and the suggestions are the same
