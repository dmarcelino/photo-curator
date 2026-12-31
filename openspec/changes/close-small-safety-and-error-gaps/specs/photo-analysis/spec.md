# Spec Delta

## ADDED Requirements

### Requirement: Steps of the page name the photos they couldn't read
When Cull, Dedup or Rank on the page ran to its end, its status SHALL name the photos that the step couldn't read, in the same words in all three: how many, and the names of the first three. A photo that a complete Cull couldn't measure SHALL NOT be measured by a Dedup or Rank that builds on that Cull, and is named by Cull only. With a range of dates, each step SHALL also name the photos whose date is out of reach when it starts.

#### Scenario: Damaged photo in Dedup
- **WHEN** Dedup runs for a folder with a damaged photo `broken.jpg`, without a Cull before
- **THEN** it processes the other photos, and its status begins with "Done" and has "couldn't read 1 file: broken.jpg"

#### Scenario: Damaged photo in Rank
- **WHEN** Rank runs for a folder with a damaged photo `broken.jpg`, without a Cull or Dedup before
- **THEN** it ranks the other photos, and its status begins with "Done" and has "couldn't read 1 file: broken.jpg"

#### Scenario: More than three
- **WHEN** Dedup couldn't read five photos
- **THEN** its status says "5 files", names three of them and says "and 2 more"

#### Scenario: Nothing left
- **WHEN** Rank can't read any photo of the folder
- **THEN** its status says that it ranked 0 photos, and names those that it couldn't read

#### Scenario: Nothing of the selected file type
- **WHEN** Rank runs for HEIC files only, in a folder with a damaged `broken.jpg` and no HEIC file
- **THEN** its status says that there are no HEIC images to rank, and names `broken.jpg`, which it tried to score with the photos that are left out

#### Scenario: After a complete Cull
- **WHEN** Cull couldn't read `broken.jpg` and named it, and Rank runs for the same folder
- **THEN** Rank doesn't try to measure `broken.jpg` again, and its status doesn't name it

#### Scenario: All photos can be read
- **WHEN** Dedup or Rank could read every photo
- **THEN** its status is the same as before this change

#### Scenario: With People Coverage
- **WHEN** Rank with People Coverage could measure a photo, but couldn't look for faces in it
- **THEN** its status says in how many photos it couldn't look for faces, as before, and doesn't name that photo as unreadable

#### Scenario: Command line
- **WHEN** `python -m curator run` processes a folder with a damaged photo
- **THEN** its result names the photo with the reason `unreadable`, its message counts it, and the exit code is 3, as before
