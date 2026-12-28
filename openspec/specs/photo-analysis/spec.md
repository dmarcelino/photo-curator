# photo-analysis Specification

## Purpose

Measures every photo in a folder, labels and groups the photos, and selects the best ones, while keeping enough information about the others for a different selection later.

## Requirements

### Requirement: Every photo is measured
The app SHALL measure and score every readable photo in the folder, also when its label or the current settings leave it out of the selection.

#### Scenario: Blurry photo
- **WHEN** a folder with a blurry photo is culled, deduped and ranked
- **THEN** the blurry photo has a score, and it is not in the TOP N

#### Scenario: Similar photos
- **WHEN** a folder contains three similar photos and is culled, deduped and ranked
- **THEN** all three have a score and are known as one group, and one of them can be in the TOP N

#### Scenario: Unreadable photo
- **WHEN** a photo can't be read
- **THEN** the other photos are processed, the result names the unreadable one, and the next run tries it again

### Requirement: Standard selection
The standard selection SHALL contain the TOP N photos by weighted score, without blurry photos, with only the best photo of each group of similar photos, and only of the chosen file type and RAW+JPG setting.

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

### Requirement: Saved measurements are reused
The app SHALL save what it measured and reuse it for as long as the photo's content and the way of measuring are the same, also with other settings, after a restart, and between the page and the command line.

#### Scenario: Second run
- **WHEN** a folder is processed again after a restart
- **THEN** no photo is decoded for measuring, and the result is the same

#### Scenario: Other settings
- **WHEN** the user runs Cull again with another strictness, or Rank with other weights
- **THEN** the result follows the new settings and no photo is decoded for measuring

#### Scenario: Renamed or moved photo
- **WHEN** a measured photo is renamed, or its folder is moved
- **THEN** its measurements are reused

#### Scenario: Edited photo
- **WHEN** a photo is replaced by a different one with the same name
- **THEN** the new photo is measured, and nothing from the old one is used for it

#### Scenario: Improved measuring
- **WHEN** a new version of the app measures sharpness for Cull in a different way
- **THEN** that measurement is repeated and the others are reused

### Requirement: Interrupted runs continue
The app SHALL save each photo's measurements as soon as they are complete, so that the next run continues with the photos that are not yet measured.

#### Scenario: Stopped run
- **WHEN** a run is stopped after 100 of 250 photos and started again
- **THEN** only the other 150 photos are decoded for that step

#### Scenario: App killed
- **WHEN** the app is killed while it measures a photo
- **THEN** the next run measures that photo again, and the photos before it are reused

### Requirement: Photos that change during a run
The app SHALL NOT save measurements of a photo that changed while it was being measured.

#### Scenario: Photo overwritten by another program
- **WHEN** another program replaces a photo while the app is measuring it
- **THEN** the photo is reported as changed and is measured again in the next run
