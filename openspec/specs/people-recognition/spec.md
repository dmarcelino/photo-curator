# people-recognition Specification

## Purpose

Finds the faces in a photo folder and groups them into anonymous people, so that the user can see who appears in which photos and later features can take it into account.

## Requirements

### Requirement: Finding faces
The app SHALL look for faces in every readable photo of the folder, whatever its tier, group, file type or score, when the user starts People.

#### Scenario: Blurry photos and duplicates
- **WHEN** the user runs Cull and Dedup and then starts People
- **THEN** faces in blurry photos and in duplicates are found too

#### Scenario: People without earlier steps
- **WHEN** the user starts People for a folder that was never culled
- **THEN** it works on all readable photos of the folder

#### Scenario: Photo without faces
- **WHEN** a photo shows no faces
- **THEN** it is processed without a problem and appears in no row

#### Scenario: Unreadable photo
- **WHEN** a photo can't be read
- **THEN** the other photos are processed and the status says how many could not be read

### Requirement: Grouping faces into people
The app SHALL group similar faces of one folder into people. The same faces and settings SHALL always give the same groups.

#### Scenario: Same person in several photos
- **WHEN** faces in three photos are alike enough
- **THEN** they are shown as one person who appears in three photos

#### Scenario: Two faces in one photo
- **WHEN** two faces in the same photo are alike
- **THEN** they are shown as two people

#### Scenario: Chain of similar faces
- **WHEN** face A is like face B and B is like C, but the group as a whole is not alike enough
- **THEN** the app doesn't merge all three into one person

#### Scenario: Person who appears once
- **WHEN** a face is not alike enough to any other
- **THEN** it is shown as a person who appears in one photo

### Requirement: Faces that are too small to compare
The app SHALL keep faces that are too small for a reliable comparison out of the groups, and SHALL show them separately with their number.

#### Scenario: Person in the background
- **WHEN** a photo contains a face that is too small to compare
- **THEN** the face appears under "Too small to compare" and in no person's row

### Requirement: Faces that are only partly visible
The app SHALL NOT show a group as a person if all its faces are cut off by the edge of the photo. It SHALL show these faces separately with their number. A cut-off face that is alike enough to a completely visible one SHALL stay in that person's row.

#### Scenario: Only cut-off faces
- **WHEN** every face of a group is cut off by the edge of its photo
- **THEN** the faces appear under "Only partly visible" and in no person's row

#### Scenario: Cut-off face of a recognised person
- **WHEN** a cut-off face is grouped with a completely visible face
- **THEN** both are in the same person's row

### Requirement: Choosing how alike faces must be
The page SHALL let the user change how alike two faces must be to count as the same person, and SHALL show the new groups without looking at the photos again.

#### Scenario: Stricter setting
- **WHEN** the user moves the slider to a stricter value after People has finished
- **THEN** the rows change at once and no photo is decoded for finding faces

### Requirement: People view
The page SHALL show one row per person with face thumbnails and the number of photos, with the people who appear in the most photos first. Selecting a face SHALL open its photo.

#### Scenario: Finished run
- **WHEN** People finishes for a folder with several people
- **THEN** each person has a row, and people who appear in only one photo come after the others

#### Scenario: More faces than fit in the window
- **WHEN** a person has more faces than fit next to each other
- **THEN** a button in the row shows all of them, and the row stays open when the groups change

#### Scenario: Opening a photo
- **WHEN** the user selects a face
- **THEN** the photo it comes from opens in the large view

### Requirement: Anonymous people
The app SHALL show people without names and SHALL NOT derive a name, age, gender, ethnicity or relationship from a face. It SHALL NOT connect people from different folders.

#### Scenario: Same person in two folders
- **WHEN** the user runs People on two folders with the same person
- **THEN** nothing on the page connects the two

### Requirement: Optional and separate from the selection
Without the model files, everything except People and People Coverage SHALL work as before. Running People SHALL NOT change tiers, groups of similar photos, scores or the standard selection. The selection SHALL take people into account only if the user switches People Coverage on.

#### Scenario: Not installed
- **WHEN** the user opens People and the model files are not installed
- **THEN** the page explains which command installs them, and starts no download

#### Scenario: Damaged model file
- **WHEN** a model file is incomplete or was changed
- **THEN** People doesn't use it and explains how to install it again

#### Scenario: Same selection
- **WHEN** the same folder is ranked before and after running People, without People Coverage
- **THEN** the TOP N is the same

### Requirement: Face data is saved and reused per model
The app SHALL save what it found in each photo as soon as the photo is done, and reuse it under the same rules as other measurements. It SHALL never compare faces that were measured by different models.

#### Scenario: Second run
- **WHEN** People runs again on an unchanged folder after a restart
- **THEN** no photo is decoded for finding faces, and the people are the same

#### Scenario: Stopped run
- **WHEN** the user stops People and starts it again
- **THEN** it continues with the photos that are not done yet

#### Scenario: Another model
- **WHEN** a version of the app uses another model and later goes back to the first
- **THEN** each model uses only its own face data, and the first model's data is reused

### Requirement: Face data stays private and can be deleted
The app SHALL keep face data only in its private data folder and face thumbnails only in its temporary folder, and SHALL NOT write any of it into exports or results. The user SHALL be able to delete all of it without losing other data.

#### Scenario: Export
- **WHEN** the user exports photos after running People
- **THEN** the exported files and the result of the export contain no face data

#### Scenario: Removing people recognition
- **WHEN** the user removes people recognition with the command for it
- **THEN** the model files, the face data and the face thumbnails are gone, and manual marks and other measurements are still there
