# Spec Delta

## ADDED Requirements

### Requirement: Exporting from Finish
The page SHALL offer the export in the step Finish as soon as the chosen folder is ranked, whether or not improvements were looked for. The button that exports SHALL say how many photos it will export.

#### Scenario: Without a search
- **WHEN** a folder is ranked, and the user opens Finish and exports at once
- **THEN** the TOP N is exported, with the crops that were accepted earlier

#### Scenario: Number of photos
- **WHEN** TOP N is 50, and only 38 photos can be selected
- **THEN** the button says 38

#### Scenario: Export goes on in another step
- **WHEN** the user opens another step while an export is running
- **THEN** the export continues, and its progress and the button that stops it stay visible

### Requirement: Several photos at once
The export SHALL convert several photos at the same time on a computer with enough processor cores: half of the cores, at most eight. The files, the order, and the reported failures and notes MUST NOT depend on how many that are.

#### Scenario: Same result
- **WHEN** the same photos are exported one at a time and eight at a time
- **THEN** both exports have the same files with the same content, and report the same failures and notes in the same order

#### Scenario: Stopping with several in progress
- **WHEN** the user stops an export while several photos are being converted
- **THEN** those are finished and counted, no other photo is started, and no incomplete photo is left

## MODIFIED Requirements

### Requirement: Output folder outside the photo folder
If the user chooses no output folder on the page, the app SHALL export to the Downloads folder of the system. The app SHALL require an existing output folder and SHALL refuse one that is the photo folder or lies inside it. The check MUST hold for symbolic links and for different spellings of the same path.

#### Scenario: No output folder chosen
- **WHEN** the user starts an export on the page without choosing an output folder
- **THEN** the photos go to a new folder in Downloads, and the page says so before and after the export

#### Scenario: Downloads can't be used
- **WHEN** no output folder is chosen, and Downloads doesn't exist or is the photo folder
- **THEN** the app refuses the export, explains why, and writes nothing

#### Scenario: Output folder inside the photo folder
- **WHEN** the output folder is the photo folder, a subfolder of it, or a symbolic link to either
- **THEN** the app refuses the export and explains why

#### Scenario: Parent of the photo folder
- **WHEN** the output folder is the parent of the photo folder
- **THEN** the export is made next to the photo folder

#### Scenario: Remembered choice
- **WHEN** the user returns after an earlier export in the same browser
- **THEN** the output folder and profile from that export are filled in

#### Scenario: Remembered folder is gone
- **WHEN** the user starts an export and the remembered output folder no longer exists
- **THEN** nothing is written, the page names the missing folder and empties the field, and the next export goes to Downloads unless the user chooses another folder

### Requirement: Each export gets a new folder
Every export SHALL create a new folder in the output folder. In an output folder that the user chose, it SHALL be named after the photo folder and the profile. In Downloads, because none was chosen, it SHALL be named after the day of the export. The app MUST NOT change or remove anything that is already in the output folder.

#### Scenario: Exporting twice
- **WHEN** the user exports `Christmas` with WhatsApp HD twice to a folder they chose
- **THEN** the photos go to `Christmas - WhatsApp HD` and `Christmas - WhatsApp HD 2`, and the first folder is unchanged

#### Scenario: Exporting twice to Downloads
- **WHEN** the user exports twice on 29 December 2026 without choosing an output folder
- **THEN** the photos go to `2026-12-29_Photo_Curator_Photos` and `2026-12-29_Photo_Curator_Photos 2` in Downloads, and the first folder is unchanged
