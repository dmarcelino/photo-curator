# originals-protection Specification

## Purpose

Guarantees that the user's photo folder is only ever read, so that no feature, failure or mistaken click can change, move or lose an original photo.

## Requirements

### Requirement: The photo folder is read-only
The app SHALL NOT create, change, rename, move or delete anything in the photo folder or its subfolders, including file contents, modification times and permissions.

#### Scenario: Full pipeline
- **WHEN** the user runs Cull, Dedup and Rank on a folder and exports the result
- **THEN** the folder has the same files, contents, modification times and permissions as before

#### Scenario: Stopped or failed run
- **WHEN** a step or export is stopped, or fails on an unreadable photo
- **THEN** the photo folder is unchanged

#### Scenario: Folder without write permission
- **WHEN** the user processes a photo folder that the app cannot write to
- **THEN** Cull, Dedup, Rank and export work as they do for any other folder

#### Scenario: Files left by earlier versions
- **WHEN** the photo folder contains `Blurred/`, `Duplicates/`, `TOP_N/`, `PhoneBG/` or a signature cache from an earlier version
- **THEN** the app leaves them unchanged

### Requirement: Review decisions are labels
Marking a photo sharp, soft or blurry, or finding that it is a duplicate, SHALL only change how the app treats the photo. The photo's path MUST stay the same.

#### Scenario: Marking a photo blurry
- **WHEN** the user marks a sharp photo as blurry
- **THEN** the counts are updated, later Dedup and Rank runs leave the photo out of their results but keep its measurements, and the file stays where it is

#### Scenario: Marking a photo sharp again
- **WHEN** the user marks a blurry photo as sharp or soft
- **THEN** later Dedup and Rank runs include the photo again

#### Scenario: Duplicates
- **WHEN** Dedup finds that several photos show the same shot
- **THEN** at most one of them can be in the TOP N, the others keep their measurements, and all the files stay where they are

### Requirement: Manual marks are remembered
The app SHALL remember the tiers that the user set by hand and apply them in every later Cull of that folder, also after a restart, in place of the measured tier. It SHALL keep them with its own files, outside the photo folder.

#### Scenario: Cull runs again
- **WHEN** the user marks a sharp photo as blurry and Cull runs again, on its own or as part of God Mode
- **THEN** the photo is still blurry, later steps leave it out, and the Cull status says how many photos were marked by hand

#### Scenario: Restart
- **WHEN** the user marks photos, restarts the app and runs Cull on the same folder
- **THEN** the marks are applied

#### Scenario: Another step is opened before the mark is saved
- **WHEN** the user changes a tier in Cull and opens Rank before the app has answered
- **THEN** Rank shows the ranking and no photos of Cull, and Cull shows the new tier when the user opens it again

#### Scenario: Photo replaced by another
- **WHEN** a marked photo is replaced by a different file with the same name
- **THEN** the new photo gets its measured tier

#### Scenario: Renamed photo
- **WHEN** a marked photo is renamed within its folder
- **THEN** the mark is applied under the new name

#### Scenario: Copy of a marked photo
- **WHEN** the folder contains an exact copy of a marked photo under another name
- **THEN** the mark applies only to the photo that the user marked

### Requirement: No operations that move or delete originals
The app SHALL NOT offer any control or local API operation that moves, renames, changes or deletes a file in the photo folder.

#### Scenario: Former move operation
- **WHEN** a client calls an operation that moved files in an earlier version
- **THEN** the app answers that it does not exist and no file changes

### Requirement: App files stay outside the photo folder
The app SHALL keep its own data, caches, thumbnails and settings outside the photo folder, and SHALL refuse a photo folder that contains the places where it keeps them.

#### Scenario: Repeated Dedup run
- **WHEN** the user runs Dedup twice on an unchanged folder
- **THEN** the second run reuses the saved signatures, and no cache file appears in the photo folder

#### Scenario: Folder that contains the app's files
- **WHEN** the user chooses a folder that contains the app's settings, cache or permanent data, such as their whole home folder
- **THEN** the app does not start the run and asks for a more specific folder

#### Scenario: Data folder inside the photo folder
- **WHEN** the environment variable for the data folder names a folder inside the photo folder
- **THEN** the page and the command line refuse the photo folder and write nothing in it
