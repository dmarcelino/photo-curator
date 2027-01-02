# Spec Delta

## MODIFIED Requirements

### Requirement: Exported selection and order
An export SHALL contain the TOP N photos as ranked when it starts, without the photos the user removed. File names SHALL start with the rank and keep the original name, unless the user chose to keep the original file names.

#### Scenario: Ranked photos
- **WHEN** the TOP 2 are `b.heic` and `a.jpg` and they are exported with WhatsApp HD
- **THEN** the export folder contains `001_b.jpg` and `002_a.jpg`

#### Scenario: Changes during an export
- **WHEN** the user changes the weights or browses to another folder while an export is running
- **THEN** the running export is not affected

## ADDED Requirements

### Requirement: Original file names
The export panel in Finish SHALL have a switch, off at first, that keeps the original file names, and `run` SHALL have an option for the same. With it, an exported file SHALL have the name of its photo without the rank, with the extension that the profile gives it. The page SHALL remember the switch as it remembers the profile.

#### Scenario: Original names
- **WHEN** the TOP 2 are `b.heic` and `a.jpg`, and they are exported with WhatsApp HD and original file names
- **THEN** the export folder contains `b.jpg` and `a.jpg`

#### Scenario: Exact copies
- **WHEN** `b.heic` is exported with the profile for original files and original file names
- **THEN** the export folder contains `b.heic`

#### Scenario: Off by default
- **WHEN** the user exports without changing the switch
- **THEN** every file name starts with the rank

### Requirement: Two photos with the same exported name
If two photos of an export with original file names would get the same name, also when the names differ only in case, the better ranked photo SHALL keep the name, and the other one SHALL get a number after its name, starting with 2, that no file of the export has. No photo whose name is its own alone SHALL be renamed. The export's result SHALL name each photo that got a number, with its new name.

#### Scenario: RAW and JPG of one shot
- **WHEN** the TOP 2 are `IMG_1.JPG` and `IMG_1.CR2`, and they are exported with WhatsApp HD and original file names
- **THEN** the export folder contains `IMG_1.jpg` and `IMG_1 2.jpg`, and the result says that `IMG_1.CR2` was exported as `IMG_1 2.jpg`

#### Scenario: Only the case differs
- **WHEN** `a.jpg` and `A.JPG` are exported as exact copies with original file names
- **THEN** both are in the export folder, and the second one has a number after its name

#### Scenario: The numbered name exists too
- **WHEN** `a.heic`, `a.jpg` and `a 2.jpg` are exported with WhatsApp HD and original file names
- **THEN** `a 2.jpg` keeps its name, and the photo that needs a number gets `a 3.jpg`
