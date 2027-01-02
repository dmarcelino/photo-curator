# photo-decisions Specification

## Purpose
Lets the user decide about single photos, by including or removing them, and makes every step, the export and the command line follow these decisions until the user takes them back.

## Requirements

### Requirement: Including a photo
The large view of a photo SHALL have a button that includes the photo, in Cull, Dedup, Rank, Finish and People, and that takes the inclusion back. The page SHALL show in the large view and on the photo's card that a photo is included.

#### Scenario: Including from the large view
- **WHEN** the user opens a photo in the large view of any step and presses "Include"
- **THEN** the button says that the photo is included, and the photo's card has a mark that says so

#### Scenario: Taking it back
- **WHEN** the user presses the button of an included photo again
- **THEN** the photo is no longer included, and the app decides about it as about any other photo

#### Scenario: From a face
- **WHEN** the user opens a photo from a face in People and includes it
- **THEN** the photo is included, as from any other step

### Requirement: Included photos are never dropped by the app
An included photo SHALL NOT be left out because the app finds it blurry, similar to another photo or not good enough, also if the user marked it blurry by hand. It SHALL be kept by Cull, stand for its group of similar photos, and be in the selection.

#### Scenario: Blurry photo
- **WHEN** the user includes a photo that Cull finds blurry, and runs Cull, Dedup and Rank
- **THEN** Cull hands it on, and it is in the TOP N

#### Scenario: Marked blurry by hand
- **WHEN** the user marked a photo blurry by hand and then includes it
- **THEN** the photo is in the TOP N after the next Rank, and its tier is still blurry

#### Scenario: Score too low
- **WHEN** TOP N is 2, three photos are ranked, and the user includes the one with the lowest score
- **THEN** the TOP N has the included photo and the best of the other two

### Requirement: An included photo stands for its group
Of a group of similar photos, Dedup SHALL keep the included photo in place of the sharpest one. If several photos of a group are included, it SHALL keep all of them. The groups themselves SHALL NOT change because of an inclusion.

#### Scenario: Another frame of a burst
- **WHEN** a burst of five photos is one group, and the user includes one that is not the sharpest
- **THEN** Dedup keeps the included photo for this group, and not the sharpest one

#### Scenario: Two frames of a burst
- **WHEN** the user includes two photos of one group
- **THEN** Dedup keeps both, and People Coverage still counts the group once

#### Scenario: Included after Dedup
- **WHEN** Dedup has run, and the user then includes another photo of a group in Cull
- **THEN** Dedup shows the included photo in place of the one it kept, without running again

### Requirement: The user's filters win over an inclusion
An included photo SHALL NOT be selected if it is outside the range of dates, not of the chosen file type, the half of a RAW+JPG pair that the setting leaves out, or unreadable. Rank and Finish SHALL name the included photos that are not selected for one of these reasons, with the reason.

#### Scenario: Another file type
- **WHEN** the user included a RAW photo, and ranks with "JPG only"
- **THEN** the photo is not in the TOP N, and Rank says that it is included but of another file type

#### Scenario: Outside the dates
- **WHEN** an included photo was taken outside the range of dates that Rank uses
- **THEN** it is not in the TOP N, and Rank says that it is outside the dates

### Requirement: Including and removing exclude each other
A photo SHALL be included, removed or neither. Including a removed photo SHALL take the removal back, and removing an included photo SHALL take the inclusion back.

#### Scenario: Removing an included photo
- **WHEN** the user removes an included photo in Rank
- **THEN** it is no longer in the TOP N and no longer included

#### Scenario: Including a removed photo
- **WHEN** the user opens a removed photo from Cull or People and includes it
- **THEN** it no longer counts as removed

### Requirement: Decisions are remembered per folder
The app SHALL save which photos of a folder are included and which are removed, and SHALL apply both in every later step, also after a restart and after Start in any step. A decision belongs to the file in its folder, as a tier set by hand does.

#### Scenario: After a restart
- **WHEN** the user includes one photo and removes another, restarts the app and runs God Mode on the folder
- **THEN** the included photo is in the TOP N and the removed one is not

#### Scenario: Renamed photo
- **WHEN** an included photo is renamed within its folder
- **THEN** it is still included under the new name

#### Scenario: Replaced photo
- **WHEN** an included photo is replaced by another file with the same name
- **THEN** the new file is not included

### Requirement: A decision that the ranking doesn't have yet
A change of a decision SHALL NOT measure any photo. If an inclusion, or taking one back, changes which photos Rank would take, Rank and Finish SHALL say that the TOP N can be out of date, until Rank runs again. Otherwise the TOP N SHALL follow the decision at once. Rank SHALL build on a Dedup only while Cull hands on the photos that this Dedup was made from: not after an inclusion or a tier set by hand changed them, and again once that is taken back.

#### Scenario: Included photo that was ranked
- **WHEN** the user includes a ranked photo that is below the TOP N
- **THEN** it is in the TOP N at once, and no note appears

#### Scenario: Included photo that was left out
- **WHEN** the user includes a photo that Cull left out as blurry, after the folder was ranked
- **THEN** Rank and Finish say that the included photos changed and that running Rank again updates the TOP N

#### Scenario: Ranked again
- **WHEN** the user then runs Rank again
- **THEN** the photo is in the TOP N, and the note is gone

#### Scenario: An inclusion that is taken back
- **WHEN** the user includes a blurry photo after Dedup, takes that back, and runs Rank
- **THEN** Rank builds on that Dedup, as before the inclusion, and no note appears

#### Scenario: A tier that was set while the photo was included
- **WHEN** the user marks an included photo of a ranked folder blurry by hand, and then takes the inclusion back
- **THEN** Rank and Finish say that Cull changed and that the TOP N can be out of date
