# Spec Delta

## ADDED Requirements

### Requirement: Ignoring people
The People view SHALL let the user ignore each person with one action and undo it, whether they appear in several photos or in one. Ignoring someone SHALL NOT change how faces are grouped, any photo, tier or score, or the standard selection.

#### Scenario: Another guest in a restaurant
- **WHEN** the user ignores a person who appears in only one photo
- **THEN** that person is ignored, and the photo and the other people in it are not affected

#### Scenario: Undo
- **WHEN** the user undoes ignoring a person
- **THEN** the person counts again as before

#### Scenario: Several people one after the other
- **WHEN** the user ignores a person
- **THEN** their faces stay where they are, visibly ignored and with a way to undo it, until the view is loaded again

#### Scenario: Not saved
- **WHEN** ignoring a person can't be saved
- **THEN** the page says why and doesn't show the person as ignored

### Requirement: When an ignored person counts again
A person SHALL be ignored only while every face in their row was ignored by the user. If only some faces of a row were, the person SHALL count, and the row SHALL say how many of its faces are ignored.

#### Scenario: Row splits
- **WHEN** the user ignores a person and then makes the slider stricter, so that the row splits into two
- **THEN** both people are ignored

#### Scenario: Two ignored people become one
- **WHEN** a looser setting joins the rows of two ignored people
- **THEN** the person is ignored

#### Scenario: Another face joins
- **WHEN** a face that was not ignored joins the row of an ignored person, because of the slider or a new photo
- **THEN** the person counts again, and the row says that some of its faces are ignored
- **AND** the user can ignore the whole row again with one action

### Requirement: Ignored people are remembered per folder
The app SHALL save which faces the user ignored, for the photo folder in which it was done, and SHALL use it after a restart. It SHALL NOT ignore anyone in another folder because of it.

#### Scenario: Restart
- **WHEN** the user ignores a person, restarts the app and runs People again on the unchanged folder
- **THEN** the person is still ignored

#### Scenario: Renamed photo
- **WHEN** a photo with an ignored face gets another name in the same folder
- **THEN** the face is still ignored

#### Scenario: Edited photo
- **WHEN** a photo with an ignored face is replaced by another one or edited
- **THEN** no face in it is ignored

#### Scenario: Copy in another folder
- **WHEN** a photo with an ignored face is copied to another folder, and People runs there
- **THEN** the face is not ignored there

## MODIFIED Requirements

### Requirement: People view
The page SHALL show one row per person with face thumbnails and the number of photos, with the people who appear in the most photos first. Ignored people SHALL have their own section after the others, and SHALL NOT be in the number of people. Selecting a face SHALL open its photo.

#### Scenario: Finished run
- **WHEN** People finishes for a folder with several people
- **THEN** each person has a row, and people who appear in only one photo come after the others

#### Scenario: More faces than fit in the window
- **WHEN** a person has more faces than fit next to each other
- **THEN** a button in the row shows all of them, and the row stays open when the groups change

#### Scenario: Opening a photo
- **WHEN** the user selects a face
- **THEN** the photo it comes from opens in the large view

#### Scenario: Ignored people
- **WHEN** the People view is loaded for a folder in which people were ignored
- **THEN** they are only in the section for ignored people, with their number and a way to undo it for each

### Requirement: Face data stays private and can be deleted
The app SHALL keep face data, including which faces are ignored, only in its private data folder and face thumbnails only in its temporary folder, and SHALL NOT write any of it into exports or results. The user SHALL be able to delete all of it without losing other data.

#### Scenario: Export
- **WHEN** the user exports photos after running People
- **THEN** the exported files and the result of the export contain no face data

#### Scenario: Removing people recognition
- **WHEN** the user removes people recognition with the command for it
- **THEN** the model files, the face data, what was ignored and the face thumbnails are gone, and the tiers that the user set by hand and other measurements are still there
