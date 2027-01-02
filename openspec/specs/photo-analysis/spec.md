# photo-analysis Specification

## Purpose

Measures every photo in the chosen date range of a folder, labels and groups the photos, and selects the best ones, while keeping enough information about the others for a different selection later.

## Requirements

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

### Requirement: Selected photos come first
Rank SHALL score the photos that can be in the standard selection before the photos that are left out.

#### Scenario: Stopped while scoring the photos that are left out
- **WHEN** the user stops Rank without People Coverage after all photos that can be selected have a score
- **THEN** the TOP N is the same as after a complete run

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
The app SHALL save each photo's measurements as soon as they are complete, so that the next run continues with the photos that are not yet measured. After a request to stop, the app SHALL finish and save the photos that it is already processing, and start no others.

#### Scenario: Stopped run
- **WHEN** a run is stopped after 100 of 250 photos and started again
- **THEN** no photo that was measured completely is decoded again for that step, also those that were finished after the request to stop

#### Scenario: App killed
- **WHEN** the app is killed while it measures photos
- **THEN** the next run measures those photos again, and the photos that were complete before are reused

#### Scenario: App closed
- **WHEN** the user closes the app with Ctrl-C while the page processes a large folder
- **THEN** it ends after the few photos that it has already taken on, and not after the whole folder

### Requirement: Photos that change during a run
The app SHALL NOT save measurements of a photo that changed while it was being measured.

#### Scenario: Photo overwritten by another program
- **WHEN** another program replaces a photo while the app is measuring it
- **THEN** the photo is reported as changed and is measured again in the next run

### Requirement: Several photos at the same time
On a computer with at least four processor cores, the app SHALL process several photos at the same time in every step that measures photos. The result SHALL be the same as with one photo at a time, including the order of everything that is listed.

#### Scenario: Same result
- **WHEN** a folder with JPEG, HEIC and RAW photos is processed with one photo at a time, and with several at a time
- **THEN** the measurements, tiers, groups, scores, faces and the selection are identical

#### Scenario: A later photo is ready first
- **WHEN** a small photo is ready before a larger one that comes earlier in the folder
- **THEN** the groups and lists are the same as when the photos are ready in their order

#### Scenario: Photo with a problem
- **WHEN** one of the photos that are processed at the same time is damaged, removed or changed
- **THEN** the problem is reported for that photo only, and the others are processed and saved

#### Scenario: Saving fails
- **WHEN** a measurement can't be saved while other photos are being processed
- **THEN** the step ends with the same message as with one photo at a time

### Requirement: Steps of the page name the photos they couldn't read
When Cull, Dedup or Rank on the page ran to its end, its status SHALL name the photos that the step couldn't read, in the same words in all three: how many, and the names of the first three. A photo that a complete Cull couldn't measure SHALL NOT be measured by a Dedup or Rank that builds on that Cull, and is named by Cull only. With a range of dates, each step SHALL also name the photos whose date is out of reach when it starts. The numbers in Dedup's final status SHALL count only the photos that it could measure, as Cull's do: a photo that it names as unread is neither one of the unique photos nor part of their total. Such a photo still has a card in Dedup's list and counts in the number of unique photos next to it, so the status SHALL also say that the photos that weren't compared are kept too.

#### Scenario: Damaged photo in Dedup
- **WHEN** Dedup runs for a folder with a damaged photo `broken.jpg`, without a Cull before
- **THEN** it processes the other photos, and its status begins with "Done" and has "couldn't read 1 file: broken.jpg"

#### Scenario: Dedup's count
- **WHEN** Dedup runs for a folder with three photos that differ and a damaged photo `broken.jpg`, without a Cull before
- **THEN** its status says "3 unique of 3 (100%) · 0 dupes" and "couldn't read 1 file: broken.jpg", where it said "4 unique of 4" before
- **AND** it says "the photo that wasn't compared is kept too", because the list shows four photos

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
