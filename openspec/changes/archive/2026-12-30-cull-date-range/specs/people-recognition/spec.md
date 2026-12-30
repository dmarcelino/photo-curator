# Spec Delta

## MODIFIED Requirements

### Requirement: Finding faces
The app SHALL look for faces in every readable photo in the date range, whatever its tier, group, file type or score, when the user starts People. Without a chosen range, that is every readable photo of the folder.

#### Scenario: Blurry photos and duplicates
- **WHEN** the user runs Cull and Dedup and then starts People
- **THEN** faces in blurry photos and in duplicates are found too

#### Scenario: People without earlier steps
- **WHEN** the user starts People for a folder that was never culled, without choosing a range
- **THEN** it works on all readable photos of the folder

#### Scenario: Photo without faces
- **WHEN** a photo shows no faces
- **THEN** it is processed without a problem and appears in no row

#### Scenario: Unreadable photo
- **WHEN** a photo can't be read
- **THEN** the other photos are processed and the status says how many could not be read

#### Scenario: Two events with different guests
- **WHEN** a folder has photos of a lunch and of a dinner, and People runs with the range of the lunch
- **THEN** only the people in the photos of the lunch are shown
