# people-recognition Specification

## Purpose

Finds the faces in a photo folder and groups them into anonymous people, so that the user can see who appears in which photos and later features can take it into account.

## Requirements

### Requirement: Finding faces
The app SHALL look for faces in every readable photo in the date range, whatever its tier, group, file type or score, when the user starts People. Without a chosen range, that is every readable photo of the folder.

#### Scenario: Blurry photos and duplicates
- **WHEN** the user runs Cull and Dedup and then starts People
- **THEN** faces in blurry photos and in duplicates are found too

#### Scenario: People without earlier steps
- **WHEN** the user starts People for a folder that was never culled, without choosing a range
- **THEN** it works on all readable photos of the folder

#### Scenario: Photo without faces
- **WHEN** a photo shows no faces
- **THEN** it is processed without a problem and appears in no row

#### Scenario: Unreadable photo
- **WHEN** a photo can't be read
- **THEN** the other photos are processed and the status says how many could not be read

#### Scenario: Two events with different guests
- **WHEN** a folder has photos of a lunch and of a dinner, and People runs with the range of the lunch
- **THEN** only the people in the photos of the lunch are shown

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
The page SHALL show one row per person with face thumbnails and the number of photos, with the people who appear in the most photos first. Ignored people SHALL have their own section after the others, and SHALL NOT be in the number of people. Selecting a face SHALL open its photo. The user SHALL be able to choose the order of the faces in each row, by rank or by date, and the choice SHALL NOT change the rows or their order. By rank, the faces of each person SHALL be ordered by the score of their photos with the weights as they are now, best first, and the faces of photos without a score SHALL come after them. By date, they SHALL be ordered by when their photos were taken, oldest first, and the faces of photos without a date SHALL come after them. The order by rank SHALL only be offered if the folder was ranked, and SHALL then be the one that is used until the user chooses the other one. Otherwise the faces SHALL be ordered by date. The browser SHALL remember the choice, also after a reload of the page and a restart of the app.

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

#### Scenario: Ranked folder
- **WHEN** Rank has run for the folder, and a person is in three photos
- **THEN** the face from the photo with the best score comes first in their row, and the order of the rows is the same as before

#### Scenario: Other weights
- **WHEN** the user changes a weight in Rank so that another photo of the person scores best, and opens People
- **THEN** the face from that photo comes first

#### Scenario: Photo without a score
- **WHEN** one of the person's photos has no score, because Rank was stopped before it got there
- **THEN** its face comes after the faces of the photos with a score

#### Scenario: By date
- **WHEN** the user chooses the order by date for a ranked folder
- **THEN** the faces in each row are in the order in which their photos were taken, the rows are the same as before, and the order by rank is no longer selected

#### Scenario: Remembered choice
- **WHEN** the user chose the order by date, and reloads the page in the same browser
- **THEN** the faces are ordered by date again

#### Scenario: Photo without a date
- **WHEN** the order is by date, and one of the person's photos has no date
- **THEN** its face comes after the faces of the photos with a date

#### Scenario: Not ranked
- **WHEN** People has run for a folder that was not ranked
- **THEN** the faces of a person are ordered by date, and the order by rank can't be chosen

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

### Requirement: Anonymous people
The app SHALL show people without names and SHALL NOT derive a name, age, gender, ethnicity or relationship from a face. It SHALL NOT connect people from different folders.

#### Scenario: Same person in two folders
- **WHEN** the user runs People on two folders with the same person
- **THEN** nothing on the page connects the two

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
