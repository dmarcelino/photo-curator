# Spec Delta

## MODIFIED Requirements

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

### Requirement: Incomplete analysis
The app SHALL apply People Coverage only when all photos in the date range were processed for it, except those that can't be read. Until then, it SHALL show the standard selection and say that people are not taken into account yet.

#### Scenario: Stopped while looking for faces
- **WHEN** the user stops Rank with People Coverage before the faces of all photos are measured
- **THEN** the page shows the standard selection and says that People Coverage is not applied
- **AND** the next run continues with the photos that are not done yet
