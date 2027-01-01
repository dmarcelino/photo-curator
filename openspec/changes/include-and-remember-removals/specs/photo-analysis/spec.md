# Spec Delta

## MODIFIED Requirements

### Requirement: Standard selection
The standard selection SHALL contain the TOP N photos by weighted score, without blurry photos, with only the best photo of each group of similar photos, and only of the chosen file type and RAW+JPG setting. A photo that the user included SHALL be in it also if it is blurry, and SHALL stand for its group in place of the best photo. A photo that the user removed SHALL NOT be in it. Included photos SHALL take their places first, and the selection SHALL be ordered by score.

#### Scenario: Same result as before
- **WHEN** a folder is culled, deduped and ranked with the default settings
- **THEN** the tiers, the groups of photos that are not blurry, and the TOP N are the same as in the version before this change

#### Scenario: Blurry photo that resembles a sharp one
- **WHEN** a blurry photo is similar to a sharp photo
- **THEN** they are in the same group, and the sharp photo represents it

#### Scenario: Blurry photo between two sharp ones
- **WHEN** a blurry photo is similar to two sharp photos that are not similar to each other
- **THEN** the two sharp photos stay in separate groups

#### Scenario: Only blurry photos
- **WHEN** every photo in the folder is blurry
- **THEN** the selection is empty and the app says that there are no photos to rank

#### Scenario: Included photos count inside TOP N
- **WHEN** TOP N is 50, and the user included 5 photos whose scores are too low for it
- **THEN** the selection has those 5 and the 45 best other photos, ordered by score

#### Scenario: More included photos than TOP N
- **WHEN** TOP N is 2, and the user included 3 photos that can be selected
- **THEN** the selection has these 3 and no others, and the app says that it is larger than TOP N because of them

#### Scenario: Removed photo
- **WHEN** the user removed the photo with the best score
- **THEN** it is not in the selection, and the next photo by score is

### Requirement: Reasons
For every photo in the folder, the result of a command line run SHALL say whether it was selected and why, and whether the user included or removed it.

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

#### Scenario: Removed by the user
- **WHEN** a run leaves out a photo that the user removed on the page
- **THEN** its reason is that it was removed

#### Scenario: Included by the user
- **WHEN** a run selects a photo that the user included
- **THEN** the result says that the user included it, and the other photos of its group name it as the photo that represents them

#### Scenario: Included, but not selected
- **WHEN** an included photo is not of the chosen file type
- **THEN** its reason is the file type, and the result still says that the user included it
