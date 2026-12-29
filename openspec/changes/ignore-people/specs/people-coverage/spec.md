# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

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
The output of `run` and its saved record SHALL contain only the numbers of people who were found, covered, not covered and ignored. They SHALL NOT say which photos show the same person, or which photos show someone who is ignored.

#### Scenario: Photo chosen for a person
- **WHEN** `run` chooses a photo so that someone appears
- **THEN** the output says that it was chosen for coverage, but not for whom

#### Scenario: Photo with an ignored person
- **WHEN** a photo in the result shows someone who is ignored
- **THEN** nothing in the output or in the saved record says so
