# people-coverage Specification

## Purpose
Chooses the photos of a gathering so that everyone who was recognised appears in the selection, and tells the user who doesn't and why.

## Requirements

### Requirement: Optional People Coverage
The user SHALL be able to choose how many photos of each person the selection aims for, on the page and on the command line, as a whole number. 0 SHALL switch People Coverage off, and every higher number SHALL switch it on. It SHALL be off by default, and the selection SHALL then be the standard selection.

#### Scenario: Off
- **WHEN** the user leaves the number at 0
- **THEN** the TOP N is the standard selection, and the app doesn't look for faces

#### Scenario: On in God Mode
- **WHEN** the user chooses 2 and starts God Mode
- **THEN** the selection takes the people into account without another step by the user

#### Scenario: Switched off again
- **WHEN** the user sets the number to 0 after Rank has finished
- **THEN** the page shows the standard selection at once

#### Scenario: Another number after Rank
- **WHEN** Rank has finished with 1, and the user changes the number to 3
- **THEN** the page shows the selection for 3 without another start, and no photo is decoded for finding faces

#### Scenario: No faces in the folder
- **WHEN** People Coverage is on and no person is recognised in the folder
- **THEN** the selection is the standard selection, and the app says that no people were found

### Requirement: Missing people recognition
If People Coverage is on and people recognition is not installed or damaged, the app SHALL say so before it measures any photo, and SHALL NOT continue with the standard selection instead. The page SHALL offer the installation there.

#### Scenario: Not installed
- **WHEN** the user switches People Coverage on in Rank and people recognition is not installed
- **THEN** the page offers to install it, and starts neither a run nor a download by itself

#### Scenario: Installed from Rank
- **WHEN** the user installs it there and it finishes
- **THEN** People Coverage is still switched on, and the user can start Rank or God Mode without another step

#### Scenario: On the command line
- **WHEN** `run` is used with People Coverage and people recognition is not installed
- **THEN** it names the command that installs it, and starts neither a run nor a download

### Requirement: The same people as in the People view
People Coverage SHALL use the people that the People view shows for the same folder, the same date range and the same setting for how alike faces must be. Faces that are too small to compare or only partly visible SHALL NOT count as people.

#### Scenario: Other setting for how alike faces must be
- **WHEN** the user changes on the People view how alike faces must be, and goes back to Rank
- **THEN** the selection follows the new groups, and no photo is decoded for finding faces

#### Scenario: People after Rank
- **WHEN** Rank with People Coverage has finished, and the user opens the People view for the same folder
- **THEN** it shows the people at once, without another start

#### Scenario: Small face in the background
- **WHEN** someone only appears with faces that are too small to compare
- **THEN** no photo is chosen for them, and they are not counted as not covered

#### Scenario: Someone who is only at the other event
- **WHEN** Rank with People Coverage runs with the range of the lunch, and someone appears only in photos of the dinner
- **THEN** no photo is chosen for them, and they are not counted as not covered

### Requirement: Everyone once
The selection SHALL first aim to show every person at least once. If there are not enough places for everyone, people who appear in several photos SHALL come before people who appear in only one.

#### Scenario: Person outside the standard selection
- **WHEN** the only photos of a person have a score that is too low for the TOP N
- **THEN** the best suitable one of them is in the selection, and the selection still has N photos

#### Scenario: More people than places
- **WHEN** there is one place left, one missing person is in five different photos and another in only one
- **THEN** the place goes to a photo of the person who is in five

#### Scenario: Group photo
- **WHEN** there are fewer places than people, and one photo shows several people who are not covered yet
- **THEN** that photo is preferred to a photo of only one of them

### Requirement: Everyone as often as the user chose
Once everyone who can be covered appears, the selection SHALL aim to show every person in a second photo, then in a third one, and so on up to the number that the user chose, as far as there are suitable photos and places. It SHALL add photos for a further appearance only when it can add none for the one before. The number SHALL NOT limit how often someone appears.

#### Scenario: Enough places
- **WHEN** the number is 2, a person has three suitable photos that are not similar to each other, and there are places left
- **THEN** at least two of them are in the selection

#### Scenario: Three photos of each person
- **WHEN** the number is 3, two people have four suitable photos each that are not similar and show nobody else, and TOP N is 6
- **THEN** the selection has three photos of each of them

#### Scenario: Only once
- **WHEN** the number is 1, everyone appears, and there are places left
- **THEN** these places are filled by score, and not for a second appearance of someone

#### Scenario: Not enough places for the last photo
- **WHEN** the number is 3, four people have four suitable photos each that are not similar and show nobody else, and TOP N is 8
- **THEN** each of them is in two photos, and nobody is in three

#### Scenario: Only one suitable photo
- **WHEN** a person has only one suitable photo
- **THEN** they count as covered, and no place stays empty because of them

#### Scenario: A similar photo is needed for a second appearance
- **WHEN** the number is 3, there are places left, and of two similar photos one would show somebody a third time and the other one somebody else a second time
- **THEN** the selection has the one for the second appearance, if nothing else is different

#### Scenario: More often than chosen
- **WHEN** the number is 1, and the photos with the best scores all show the same person
- **THEN** these photos can fill the places that coverage doesn't need

### Requirement: Similar photos count once
Photos in the same group of similar photos SHALL count as one appearance. The selection SHALL contain only one photo of a group, unless someone who has no other suitable photo would otherwise be missing.

#### Scenario: Burst
- **WHEN** a person appears only in five similar photos
- **THEN** they count as someone who appears in one photo

#### Scenario: Photo of a group with more people
- **WHEN** the best photo of a group misses someone who is not covered yet, and another photo of the group shows everyone
- **THEN** the other photo can represent the group in the selection

#### Scenario: Two photos of a group
- **WHEN** two people have no other suitable photo than a different one of the same group each, and there are places
- **THEN** both photos are in the selection

### Requirement: Sharp faces
The app SHALL measure how sharp each face is, apart from how sharp the photo is. A photo SHALL count as an appearance of a person only if their face in it is sharp enough, except as described for people without a sharp face.

#### Scenario: Sharp background
- **WHEN** a photo is sharp in the background, but the face of a person in it is blurred
- **THEN** the photo doesn't count as an appearance of that person

#### Scenario: Blurry photo with a sharp face
- **WHEN** Cull labels a photo blurry, and it has the only sharp enough face of a person
- **THEN** the photo can be chosen for that person

### Requirement: People without a sharp face
If someone who appears in several photos has no face that is sharp enough, the selection SHALL use the photo with their least blurred face, and the page SHALL mark that photo. Someone who appears in only one photo with a blurred face SHALL NOT get a place, and SHALL be reported as not covered.

#### Scenario: In several photos
- **WHEN** all faces of a person in three different photos are blurred
- **THEN** the photo with the least blurred one can be chosen for them, and is marked as having a blurred face

#### Scenario: In one photo
- **WHEN** a person appears in one photo only, and their face is blurred
- **THEN** no place is used for them, and they are listed as not covered

### Requirement: The user's decisions win
People Coverage SHALL NOT choose a photo that the user marked blurry by hand, removed from the selection, or left out with the file type or RAW+JPG setting. If the user removes a photo in Finish, it SHALL NOT choose another one instead. It SHALL keep every photo that the user included and that can be in the standard selection, and SHALL NOT exchange one for another photo. A photo that the user included SHALL count as one that can be chosen also if it is marked blurry by hand.

#### Scenario: Removed photo
- **WHEN** the user removes a photo in Rank that was chosen for someone
- **THEN** the selection is made again without it, and shows the person in another suitable photo if there is one

#### Scenario: Removed in Finish
- **WHEN** the user removes the only selected photo of a person in Finish
- **THEN** the other photos stay the same, and the person is listed as not covered, because the user removed them in Finish

#### Scenario: Marked blurry
- **WHEN** the only photo of a person was marked blurry by hand
- **THEN** it is not in the selection, and the person is listed as not covered

#### Scenario: Included photo that shows someone
- **WHEN** the user included a photo that shows a person well enough
- **THEN** that person counts as covered by it, and no other photo is chosen only for them

#### Scenario: Included photo of a group
- **WHEN** an included photo and a photo that shows more people are similar
- **THEN** the included photo stays in the selection

### Requirement: Ignored people get no places
People Coverage SHALL make the selection as if people whom the user ignored had not been recognised. It SHALL NOT exclude photos because they show ignored people.

#### Scenario: Only in a weak photo
- **WHEN** the only photo of an ignored person has a score that is too low for the standard selection, and shows nobody else
- **THEN** it is not chosen for coverage, and the person is not listed as not covered

#### Scenario: Together with someone else
- **WHEN** the best suitable photo of someone who isn't covered yet also shows an ignored person
- **THEN** the photo can be chosen like any other

#### Scenario: Good photo
- **WHEN** a photo that shows only ignored people has one of the best scores
- **THEN** it can fill a place, and its score is not changed because of them

#### Scenario: Ignored after Rank
- **WHEN** the user ignores a person after Rank has finished, and goes back to Rank
- **THEN** the selection follows at once, and no photo is decoded

#### Scenario: Everyone is ignored
- **WHEN** every person who was recognised is ignored
- **THEN** the selection is the standard selection, and the app says that everyone is ignored, not that no people were found, and the page shows their faces

### Requirement: Filling the other places
The places that are needed neither for the photos that the user included nor for coverage SHALL be filled by score with photos that can be in the standard selection. Among those, photos of people who appear less often than average SHALL be preferred slightly, and photos of people who appear more often SHALL be put back slightly. Photos without people SHALL keep their score.

#### Scenario: Nearly equal scores
- **WHEN** two photos have nearly the same score, and one shows someone who appears seldom and the other someone who appears often
- **THEN** the first one is chosen

#### Scenario: Clearly better photo
- **WHEN** a photo of someone who appears often has a much better score
- **THEN** it is chosen

#### Scenario: Included photos first
- **WHEN** TOP N is 3, one photo is included, and two people each need a photo
- **THEN** the selection has the included photo and one photo for each person, and no place is filled by score

### Requirement: Size, order and repeatability
The selection SHALL never have more than N photos, unless the user included more than N photos that can be selected: then it SHALL have all of those and no others. It SHALL be ordered by score, like the standard selection. The same photos, marks, decisions and settings SHALL always give the same selection.

#### Scenario: Too few places
- **WHEN** N places are not enough to show everyone
- **THEN** the selection has N photos, and the app reports how many people are not covered

#### Scenario: Export
- **WHEN** the user exports the selection
- **THEN** the export has the photos that the page shows, in the same order

#### Scenario: More included photos than places
- **WHEN** TOP N is 2, the user included 3 photos that can be selected, and someone is in none of them
- **THEN** the selection has these 3 photos, and that person is listed as not covered, because no place is left

### Requirement: Showing what is covered
The page SHALL say how many people are covered, mark the photos that were chosen for coverage, and show a face of each person who is not covered, with the reason. Selecting such a face SHALL open its photo. If people are ignored, the page SHALL say how many and show a face of each, labelled as ignored, and SHALL NOT count them as covered or not covered.

#### Scenario: Someone is not covered
- **WHEN** a person is not in the selection
- **THEN** the page shows their face and whether places were missing, their only face is blurred, the user left out their photos, or their photos couldn't be read

#### Scenario: Everyone is covered
- **WHEN** everyone who was recognised is in the selection
- **THEN** the page says so, and that people the app didn't recognise can still be missing

#### Scenario: Some people are ignored
- **WHEN** 15 people were recognised, three of them are ignored, and ten of the others are in the selection
- **THEN** the page says that 10 of 12 people appear and that three are ignored, and shows the faces of the two who are missing and of the three who are ignored, each with the reason

### Requirement: Results don't reveal who is in a photo
The output of `run` and its saved record SHALL contain only the numbers of people who were found, covered, not covered and ignored, and of those who appear as often as the user chose. They SHALL NOT say which photos show the same person, or which photos show someone who is ignored.

#### Scenario: Photo chosen for a person
- **WHEN** `run` chooses a photo so that someone appears
- **THEN** the output says that it was chosen for coverage, but not for whom

#### Scenario: Photo with an ignored person
- **WHEN** a photo in the result shows someone who is ignored
- **THEN** nothing in the output or in the saved record says so

#### Scenario: Someone appears less often than chosen
- **WHEN** the number is 3, and one of 12 people appears only twice
- **THEN** the output and the saved record say that 11 people appear at least 3 times, and nothing about who the other one is

### Requirement: Incomplete analysis
The app SHALL apply People Coverage only when all photos in the date range were processed for it, except those that can't be read. Until then, it SHALL show the standard selection and say that people are not taken into account yet.

#### Scenario: Stopped while looking for faces
- **WHEN** the user stops Rank with People Coverage before the faces of all photos are measured
- **THEN** the page shows the standard selection and says that People Coverage is not applied
- **AND** the next run continues with the photos that are not done yet

### Requirement: Showing how often people appear
If the user chose 2 or more, the page SHALL say how many people appear at least that often in the selection. Similar photos SHALL count once, and a photo SHALL count only for people whom it can be chosen for. Someone who appears less often SHALL count as covered, and the page SHALL NOT list them as missing.

#### Scenario: Some appear less often
- **WHEN** the number is 3, all 12 people are in the selection, and three of them appear only once or twice
- **THEN** the page says that all 12 appear and that 9 of them appear at least 3 times, and shows no face as not covered

#### Scenario: Everyone appears that often
- **WHEN** the number is 3, and all 12 people appear at least 3 times
- **THEN** the page says that everyone appears at least 3 times

#### Scenario: Once is enough
- **WHEN** the number is 1
- **THEN** the page says only how many people appear

#### Scenario: Removed in Finish
- **WHEN** the number is 2, and the user removes in Finish one of the two photos of a person
- **THEN** one person fewer counts as appearing at least twice, and the person is not listed as not covered
