# Spec Delta

## MODIFIED Requirements

### Requirement: People view
The page SHALL show one row per person with face thumbnails and the number of photos, with the people who appear in the most photos first. Ignored people SHALL have their own section after the others, and SHALL NOT be in the number of people. Selecting a face SHALL open its photo. If the folder was ranked, the faces of each person SHALL be ordered by the score of their photos with the weights as they are now, best first, and the faces of photos without a score SHALL come after them. Otherwise, and among those without a score, the faces SHALL be in the order of the photos.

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

#### Scenario: Not ranked
- **WHEN** People has run for a folder that was not ranked
- **THEN** the faces of a person are in the order of the photos
