# Spec Delta

## MODIFIED Requirements

### Requirement: Selected photos come first
Rank SHALL score the photos that can be in the standard selection before the photos that are left out.

#### Scenario: Stopped while scoring the photos that are left out
- **WHEN** the user stops Rank without People Coverage after all photos that can be selected have a score
- **THEN** the TOP N is the same as after a complete run

### Requirement: Reasons
For every photo in the folder, the result of a command line run SHALL say whether it was selected and why.

#### Scenario: Photos that are left out
- **WHEN** a run leaves out a blurry photo, a similar photo, a photo of another file type and a photo that scored too low
- **THEN** each has its own reason, and the reason for the similar photo names the photo that represents its group

#### Scenario: Photo chosen for coverage
- **WHEN** a run with People Coverage selects a photo so that someone appears
- **THEN** the result says that it was chosen for coverage, and whether it was chosen although the face is blurred

#### Scenario: Photo that made room
- **WHEN** a photo would be in the standard selection, but its place went to another photo because of People Coverage
- **THEN** its reason says so, and doesn't say that its score was too low

#### Scenario: Another photo represents a group
- **WHEN** People Coverage chooses another photo of a group than the standard selection would
- **THEN** the other photos of the group name the chosen one as the photo that represents them
