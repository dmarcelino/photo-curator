# Spec Delta

## MODIFIED Requirements

### Requirement: Optional crop suggestions
The app SHALL suggest crops only if the user switches this on in Finish or in `run`. It SHALL be off by default. Suggestions SHALL NOT change any tier, group, score or the selection.

#### Scenario: Switched off
- **WHEN** the user ranks a folder and opens Finish without switching suggestions on
- **THEN** no photo has a suggestion, and nothing is measured for suggestions

#### Scenario: Same selection
- **WHEN** the same folder is ranked and finished with and without suggestions, and the other settings are the same
- **THEN** the TOP N is the same

#### Scenario: Model is not installed
- **WHEN** the user switches suggestions on and a model file they need is missing or damaged
- **THEN** the page names the command that installs it, starts no download, and everything else works

### Requirement: Comparing and accepting
In Finish, the page SHALL mark the photos of the TOP N that have a suggestion, say how many there are, and show the whole photo next to its suggestions. A crop SHALL only be used after the user accepts it, and the user SHALL be able to undo it with one action.

#### Scenario: Comparing
- **WHEN** the user opens a photo that has two suggestions in Finish
- **THEN** the whole photo and both crops are shown next to each other, and none of the crops is accepted

#### Scenario: Going through the suggestions
- **WHEN** the user starts to review the suggestions
- **THEN** they can go from one photo with a suggestion to the next without the photos in between

#### Scenario: Accepting
- **WHEN** the user accepts a suggestion
- **THEN** Finish shows the photo as cropped, with a label that says so

#### Scenario: Undo
- **WHEN** the user undoes a crop
- **THEN** the whole photo is shown and exported again

#### Scenario: Not saved
- **WHEN** an accepted crop can't be saved
- **THEN** the page says why and doesn't show the photo as cropped

### Requirement: Accepted crops are remembered
The app SHALL save each accepted crop for the photo in its folder, and use it after a restart, also if suggestions are switched off or the models were removed. It SHALL NOT change an accepted crop by itself.

#### Scenario: Restart
- **WHEN** the user accepts a crop, restarts the app, ranks the folder and opens Finish without switching suggestions on
- **THEN** the photo is still shown as cropped, and the crop can be undone

#### Scenario: Renamed photo
- **WHEN** a photo with an accepted crop gets another name in the same folder
- **THEN** the crop still applies

#### Scenario: Edited photo
- **WHEN** a photo with an accepted crop is edited or replaced by another one
- **THEN** the crop no longer applies

#### Scenario: Copy
- **WHEN** a photo with an accepted crop is copied, in the same folder or to another one
- **THEN** the copy is not cropped

### Requirement: Measured only where needed, and reused
The app SHALL look for bodies only in photos with distant people, save the result at once, and reuse it under the same rules as other measurements. A photo in which this fails SHALL get no suggestion and SHALL NOT stop the run.

#### Scenario: Second run
- **WHEN** suggestions are made again for an unchanged folder after a restart
- **THEN** no photo is decoded for them, and the suggestions are the same

#### Scenario: Stopped run
- **WHEN** the user stops the search in Finish, or `run`, while it looks for bodies, and starts it again
- **THEN** it continues with the photos that are not done yet

#### Scenario: Unreadable photo
- **WHEN** one of the photos can't be read any more
- **THEN** it has no suggestion, and the others get theirs
