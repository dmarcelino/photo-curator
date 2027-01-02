# Spec Delta

## RENAMED Requirements

- FROM: `### Requirement: Everyone twice if possible`
- TO: `### Requirement: Everyone as often as the user chose`

## MODIFIED Requirements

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

## ADDED Requirements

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
