# Spec Delta

## ADDED Requirements

### Requirement: Rank builds on a Dedup only if it still fits
Rank on the page SHALL use the photos that Dedup kept only if that Dedup ran to its end for the same folder, Cull keeps the same photos as then, and Rank has the file type and RAW+JPG setting that Dedup had. Otherwise Rank SHALL use the photos that a complete Cull kept, or without one all photos of the folder in its dates, and, if it ranks any photo, SHALL say in its status what changed and to run Dedup again. No other setting SHALL make Rank leave a Dedup aside.

#### Scenario: Another file type
- **WHEN** a folder has one shot as a RAW file and as a JPG, Cull and Dedup ran for all file types and Dedup kept the JPG, and Rank is started for RAW files only
- **THEN** Rank ranks the RAW file, which is what `python -m curator run --type raw` selects in this folder
- **AND** its status says that the file type changed since Dedup, and to run Dedup again

#### Scenario: Another RAW+JPG setting
- **WHEN** Cull and Dedup ran for that folder with both halves of a pair allowed, and Rank is started with "keep RAW"
- **THEN** Rank ranks the RAW file, as `python -m curator run --pairs raw` does, and its status says that the RAW+JPG setting changed since Dedup, and to run Dedup again

#### Scenario: Without a Cull
- **WHEN** Dedup ran for a folder that was never culled, with "keep RAW", and Rank is started with "keep JPG"
- **THEN** Rank ranks all photos of the folder except the RAW half of each pair, and says to run Dedup again

#### Scenario: The same settings
- **WHEN** Rank is started with the file type and the RAW+JPG setting that Dedup had
- **THEN** Rank ranks the photos that Dedup kept, and its status is the same as before this change

#### Scenario: Another setting
- **WHEN** Rank is started with another strictness, similarity, TOP N, weight, People Coverage, or switch for suggestions than the steps before it had
- **THEN** Rank ranks the photos that Dedup kept, and doesn't say to run Dedup again

#### Scenario: A changed setting that selects the same photos
- **WHEN** Cull and Dedup ran for all file types in a folder that has only JPG files, and Rank is started for JPG files only
- **THEN** Rank leaves that Dedup aside too, although the file type selects the same photos, ranks what Cull kept, and says that the file type changed since Dedup, and to run Dedup again

#### Scenario: Settings that change while a step runs
- **WHEN** Dedup was started for all file types, and the user chooses another file type before it ends
- **THEN** that Dedup still counts as made for all file types: a Rank for all file types builds on it, and a Rank for the other one doesn't

#### Scenario: Nothing of the file type
- **WHEN** Dedup ran for all file types, and Rank is started for HEIC files only in a folder without one
- **THEN** its status says that there are no HEIC images to rank, as before, without a note about Dedup

#### Scenario: Dedup ran again
- **WHEN** Rank said to run Dedup again because of the file type, and the user runs Dedup and then Rank with that file type
- **THEN** Rank ranks the photos that this Dedup kept, and the note is gone

#### Scenario: Cull changed
- **WHEN** the user changed in Cull whether a photo is kept, or ran Cull again, after Dedup
- **THEN** Rank uses the photos that Cull keeps and says "Cull changed, run Dedup again to leave out duplicates", as before

#### Scenario: Similar photos without Dedup
- **WHEN** Rank leaves a Dedup aside, and the photos that Cull kept include two similar ones of the chosen file type
- **THEN** both can be in the TOP N, which is why the status says to run Dedup again

#### Scenario: Every setting is classified
- **WHEN** a setting is added to the app
- **THEN** a test fails until someone has said which step's results it makes outdated, or that it makes none

#### Scenario: Command line
- **WHEN** `python -m curator run` processes a folder
- **THEN** it culls, dedups and ranks with one set of settings, as before, and has no earlier result to build on

## MODIFIED Requirements

### Requirement: Steps of the page name the photos they couldn't read
When Cull, Dedup or Rank on the page ran to its end, its status SHALL name the photos that the step couldn't read, in the same words in all three: how many, and the names of the first three. A photo that a complete Cull couldn't measure SHALL NOT be measured by a Dedup or Rank that builds on that Cull, and is named by Cull only. With a range of dates, each step SHALL also name the photos whose date is out of reach when it starts. The numbers in Dedup's final status SHALL count only the photos that it could measure, as Cull's do: a photo that it names as unread is neither one of the unique photos nor part of their total.

#### Scenario: Damaged photo in Dedup
- **WHEN** Dedup runs for a folder with a damaged photo `broken.jpg`, without a Cull before
- **THEN** it processes the other photos, and its status begins with "Done" and has "couldn't read 1 file: broken.jpg"

#### Scenario: Dedup's count
- **WHEN** Dedup runs for a folder with three photos that differ and a damaged photo `broken.jpg`, without a Cull before
- **THEN** its status says "3 unique of 3 (100%) · 0 dupes" and "couldn't read 1 file: broken.jpg", where it said "4 unique of 4" before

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
