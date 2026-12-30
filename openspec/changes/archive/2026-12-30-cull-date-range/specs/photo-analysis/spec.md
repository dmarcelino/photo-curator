# Spec Delta

## MODIFIED Requirements

### Requirement: Every photo is measured
The app SHALL measure and score every readable photo in the date range, also when its label or the other settings leave it out of the selection. Without a chosen range, that is every readable photo in the folder.

#### Scenario: Blurry photo
- **WHEN** a folder with a blurry photo is culled, deduped and ranked
- **THEN** the blurry photo has a score, and it is not in the TOP N

#### Scenario: Similar photos
- **WHEN** a folder contains three similar photos and is culled, deduped and ranked
- **THEN** all three have a score and are known as one group, and one of them can be in the TOP N

#### Scenario: Unreadable photo
- **WHEN** a photo can't be read
- **THEN** the other photos are processed, the result names the unreadable one, and the next run tries it again

#### Scenario: Photo outside the range
- **WHEN** a folder is culled, deduped and ranked with a date range, and a photo was taken before it
- **THEN** the photo is not measured and has no score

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

#### Scenario: Outside the dates
- **WHEN** a run with a date range skips a photo that was taken at another time, and one without a date
- **THEN** the reason of both is that they are outside the dates, and the result says which one has no date
