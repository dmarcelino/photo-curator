# Spec Delta

## Purpose

Suggests a brighter version of photos in which the faces are too dark to see well, so that the user can improve exported photos without changing an original and without unnatural results.

## ADDED Requirements

### Requirement: Optional suggestions for brighter faces
The app SHALL suggest brighter versions only if the user switches this on in Finish or in `run`. It SHALL be off by default. Suggestions SHALL NOT change any tier, group, score or the selection.

#### Scenario: Switched off
- **WHEN** the user opens Finish for a ranked folder without the switch
- **THEN** no photo has a suggestion for a brighter version, and nothing is measured for it

#### Scenario: Same selection
- **WHEN** the same folder is finished with and without the switch, and the other settings are the same
- **THEN** the TOP N is the same

#### Scenario: People recognition is not installed
- **WHEN** the user switches it on and people recognition is missing or damaged
- **THEN** the page names the command that installs it, starts no download, and everything else works

### Requirement: Only photos with dark faces
The app SHALL suggest a brighter version only if the main faces have a lightness under 30 of 100, and are at least 20 darker than the rest of the photo. The main faces are those at least half as tall as the largest one. Faces that are too small to compare SHALL NOT count.

#### Scenario: In front of a window
- **WHEN** the main faces have a lightness of 17 and the rest of the photo 46
- **THEN** the photo gets a suggestion

#### Scenario: Dark evening photo
- **WHEN** the main faces have a lightness of 20 and the rest of the photo 25
- **THEN** there is no suggestion

#### Scenario: Snow
- **WHEN** the main faces have a lightness of 55 and the rest of the photo 85
- **THEN** there is no suggestion

#### Scenario: Dark skin in even light
- **WHEN** the main faces have a lightness of 28 and the rest of the photo 40
- **THEN** there is no suggestion

#### Scenario: Several people
- **WHEN** only one of five main faces is dark
- **THEN** there is no suggestion

#### Scenario: No faces
- **WHEN** no face was found in a photo
- **THEN** there is no suggestion

### Requirement: Cautious brightening
A brighter version SHALL be at most one stop brighter in any part. How much SHALL depend on how much darker the faces are than the rest of the photo, and SHALL NOT aim at the same lightness for all faces.

#### Scenario: Very dark faces
- **WHEN** the main faces are 32 darker than the rest of the photo
- **THEN** the dark parts are one stop brighter, and not more

#### Scenario: Less dark faces
- **WHEN** the main faces have a lightness of 24 and the rest of the photo 44
- **THEN** the dark parts are less than one stop brighter

### Requirement: Natural result
A brighter version SHALL change the dark parts of the whole photo, and not only the faces. No part SHALL become darker, very light parts SHALL stay almost as they are, and there SHALL be no visible edges or halos around people. Hues SHALL NOT be adjusted.

#### Scenario: Window behind the people
- **WHEN** people stand in front of a bright window, and the user compares both versions
- **THEN** the people and other dark parts are brighter, and the window looks the same

#### Scenario: Warm light
- **WHEN** a photo was taken in warm indoor light
- **THEN** the brighter version is equally warm

### Requirement: Comparing and accepting a brighter version
In Finish, the page SHALL mark the photos of the TOP N that have a suggestion, say how many there are, and show the photo next to its brighter version. It SHALL only be used after the user accepts it, and the user SHALL be able to undo it with one action.

#### Scenario: Comparing
- **WHEN** the user opens a photo with a suggestion for a brighter version
- **THEN** both versions are next to each other in the same size, and the brighter one is not accepted

#### Scenario: Accepting
- **WHEN** the user accepts the brighter version
- **THEN** Finish shows the photo brighter, with a label that says so

#### Scenario: Undo
- **WHEN** the user undoes it
- **THEN** the photo is shown and exported as it was

#### Scenario: Not saved
- **WHEN** the choice can't be saved
- **THEN** the page says why, and doesn't show the photo as brightened

### Requirement: Together with a crop
A photo SHALL be able to have an accepted crop and an accepted brighter version. Each SHALL be accepted and undone on its own. The accepted crop SHALL NOT change how bright the brighter version is.

#### Scenario: Both suggestions
- **WHEN** a photo has a suggestion for a crop and one for a brighter version, and the user reviews the suggestions
- **THEN** the page asks about one after the other, and the user can accept both, either or none

#### Scenario: Cropped first
- **WHEN** the user accepted a crop, and then compares the brighter version
- **THEN** both versions show the cropped part, and it looks the same as that part of the whole photo when brightened

#### Scenario: Undoing one
- **WHEN** both are accepted and the user undoes the crop
- **THEN** the whole photo is shown, and is still brighter

### Requirement: Accepted brighter versions are remembered
The app SHALL save each accepted brighter version for the photo in its folder, and use it after a restart, also if suggestions are switched off or people recognition was removed. It SHALL NOT change it by itself.

#### Scenario: Restart
- **WHEN** the user accepts a brighter version, restarts the app, ranks the folder and opens Finish without the switch
- **THEN** the photo is still shown brighter, and this can be undone

#### Scenario: Renamed photo
- **WHEN** the photo gets another name in the same folder
- **THEN** it is still brightened

#### Scenario: Edited or copied photo
- **WHEN** the photo is edited or replaced, or a copy of it is made
- **THEN** the edited photo and the copy are not brightened

#### Scenario: Newer version of the app
- **WHEN** a newer version of the app has other rules for suggestions
- **THEN** brighter versions that were accepted before look the same as when they were accepted

### Requirement: Lightness is measured once
The app SHALL measure how light faces are only in photos with faces that are large enough to compare, save it at once, and reuse it under the same rules as other measurements. A photo in which this fails SHALL get no suggestion and SHALL NOT stop the run.

#### Scenario: Second run
- **WHEN** suggestions are made again for an unchanged folder after a restart
- **THEN** no photo is decoded for them, and the suggestions are the same

#### Scenario: Stopped run
- **WHEN** the user stops the search while it measures how light faces are, and starts it again
- **THEN** it continues with the photos that are not done yet

#### Scenario: Unreadable photo
- **WHEN** one of the photos can't be read any more
- **THEN** it has no suggestion, and the others get theirs

### Requirement: Lightness belongs to the face data
How light faces are SHALL be treated like the other face data. Exports, results and saved records of runs SHALL NOT have it. Removing people recognition SHALL delete it, and SHALL keep the brighter versions that the user accepted.

#### Scenario: Removing people recognition
- **WHEN** the user accepted a brighter version, and then removes people recognition
- **THEN** no measured lightness of a face is left in the data, and the photo is still exported brighter

#### Scenario: Result of a run
- **WHEN** a run reports a suggestion for a brighter version
- **THEN** the result says which photo has it, and not how light a face is or where it is
