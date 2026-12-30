# Spec Delta

## MODIFIED Requirements

### Requirement: Optional and separate from the selection
Without people recognition installed, everything except People and People Coverage SHALL work as before. Running People SHALL NOT change tiers, groups of similar photos, scores or the standard selection. The selection SHALL take people into account only if the user switches People Coverage on.

#### Scenario: Not installed
- **WHEN** the user opens People and people recognition is not installed
- **THEN** the page explains what is missing and offers to install it, and starts no download by itself

#### Scenario: Damaged model file
- **WHEN** the installed model file is incomplete or was changed
- **THEN** People doesn't use it and offers to install it again

#### Scenario: Same selection
- **WHEN** the same folder is ranked before and after running People, without People Coverage
- **THEN** the TOP N is the same

### Requirement: Face data stays private and can be deleted
The app SHALL keep face data, including where faces are and which are ignored, only in its private data folder and face thumbnails only in its temporary folder, and SHALL NOT write any of it into exports or results. The user SHALL be able to delete all of it without losing other data, on the page of every package and with a command.

#### Scenario: Export
- **WHEN** the user exports photos after running People
- **THEN** the exported files and the result of the export contain no face data

#### Scenario: Removing people recognition
- **WHEN** the user removes people recognition with the command for it
- **THEN** the installed model file, all face data, also from looking for crops, what was ignored and the face thumbnails are gone, and the tiers that the user set by hand and other measurements are still there

#### Scenario: Deleting face data on the page
- **WHEN** the user presses the button for it in People and confirms
- **THEN** the face data of all photo folders, also from looking for crops, what was ignored and the face thumbnails are gone, also from the memory of the running app, and the tiers that the user set by hand, accepted crops, other measurements and the installed model file are still there

#### Scenario: Not confirmed
- **WHEN** the user presses the button and then cancels
- **THEN** nothing is deleted

#### Scenario: Deleting while a step runs
- **WHEN** a step or an export is running
- **THEN** nothing is deleted, and the page says that it has to end first

#### Scenario: Not everything could be deleted
- **WHEN** a part of the face data can't be deleted, or a damaged data file that was kept can contain some
- **THEN** the page says so and names the file

## ADDED Requirements

### Requirement: Installing on the page
Where people recognition is missing or damaged, the page SHALL offer a button that installs it, and SHALL say before what will be downloaded, from where, how large it is and under which licence. It SHALL install only a file that is exactly the expected one. This SHALL work in every package of the app.

#### Scenario: First installation
- **WHEN** the user presses the button with a network connection
- **THEN** the page shows how much is downloaded, and People works afterwards without a restart

#### Scenario: Not pressed
- **WHEN** the user opens People or switches People Coverage on and doesn't press the button
- **THEN** nothing is downloaded

#### Scenario: Stopped
- **WHEN** the user stops the download
- **THEN** nothing is installed, and the user can start it again

#### Scenario: No network or unexpected file
- **WHEN** the download fails, or the file differs from the expected one
- **THEN** nothing is installed, and the page says why, how to try again and how to install the file by hand

#### Scenario: Installed by hand
- **WHEN** the user puts the correct file into the folder that the page names
- **THEN** People uses it without a network connection

#### Scenario: The page is loaded again
- **WHEN** the user loads the page again or opens another step during the download
- **THEN** the download goes on once, and People shows its progress

#### Scenario: Other steps during the download
- **WHEN** the user runs a step that doesn't need people recognition during the download
- **THEN** the step works as usual
