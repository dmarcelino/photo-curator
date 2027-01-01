# Spec Delta

## MODIFIED Requirements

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
