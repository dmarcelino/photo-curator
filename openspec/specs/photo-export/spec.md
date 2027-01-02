# photo-export Specification

## Purpose

Lets users turn their selected photos into files for a specific use, such as sharing on WhatsApp, without risk to the originals or to other files.

## Requirements

### Requirement: Export profiles
The app SHALL export the selected photos with one profile chosen by the user, from a list that includes WhatsApp HD and Original files. WhatsApp HD SHALL be the default.

#### Scenario: First export
- **WHEN** the user opens the export controls for the first time
- **THEN** WhatsApp HD is selected, and each profile has a name and a short description

#### Scenario: Unknown profile
- **WHEN** an export is requested with a profile that does not exist
- **THEN** the app refuses the export and writes nothing

### Requirement: WhatsApp HD output
The WhatsApp HD profile SHALL produce JPEG files at quality 88 without colour subsampling (4:4:4), with the longest side at most 4096 pixels and the aspect ratio of the photo, or of its accepted crop, kept.

#### Scenario: Large photo
- **WHEN** a 6000 × 4000 photo is exported
- **THEN** the result is a JPEG of 4096 × 2731 pixels, give or take one pixel for rounding

#### Scenario: Small photo
- **WHEN** a 1600 × 1200 photo is exported
- **THEN** the result is 1600 × 1200 pixels and is not enlarged

#### Scenario: Every readable format
- **WHEN** JPEG, PNG, TIFF, BMP, WebP, HEIC and RAW photos are exported
- **THEN** each one becomes a JPEG

### Requirement: Upright photos
The WhatsApp HD profile SHALL apply the camera's rotation or mirroring to the pixels, so that the photo is upright without orientation metadata.

#### Scenario: Rotated phone photo
- **WHEN** a photo with any of the eight EXIF orientations is exported
- **THEN** the result is upright and has no orientation tag that would rotate it again

### Requirement: Correct colours
The WhatsApp HD profile SHALL convert each photo from its embedded colour profile to sRGB and include an sRGB profile in the result. A photo without a usable profile SHALL be treated as sRGB.

#### Scenario: iPhone photo in Display P3
- **WHEN** a photo with an embedded Display P3 profile is exported
- **THEN** its colours look the same as in the original, within the range of sRGB

#### Scenario: Damaged colour profile
- **WHEN** a photo has a colour profile that cannot be read
- **THEN** the photo is exported as sRGB and the result mentions it

#### Scenario: Transparent image
- **WHEN** an image with transparent areas is exported
- **THEN** those areas become white

#### Scenario: 16-bit greyscale image
- **WHEN** a 16-bit greyscale image is exported
- **THEN** its tones are scaled to 8 bits and not cut off

### Requirement: Private metadata is removed
Files made with the WhatsApp HD profile SHALL contain no metadata from the original. This covers EXIF, GPS location, XMP, IPTC, comments and embedded thumbnails.

#### Scenario: Photo with private metadata
- **WHEN** a photo with GPS location, camera details, XMP, IPTC and a comment is exported
- **THEN** none of that information is present anywhere in the exported file

### Requirement: Full resolution from RAW files
The WhatsApp HD profile SHALL develop a RAW file at full size when its embedded preview is more than 2% smaller than the size the profile would otherwise produce.

#### Scenario: Large preview
- **WHEN** a RAW file has an embedded preview that is large enough
- **THEN** the export is made from that preview

#### Scenario: Small or missing preview
- **WHEN** a 24-megapixel RAW file has only a 1620-pixel preview, or none
- **THEN** the exported photo is 4096 pixels on its longest side

### Requirement: Original files output
The Original files profile SHALL make exact copies of the selected photos in their original format.

#### Scenario: RAW photo
- **WHEN** a RAW photo is exported as an original file
- **THEN** the copy has the same content as the original

#### Scenario: Privacy warning
- **WHEN** the user selects the Original files profile
- **THEN** the app warns that the copies keep GPS location and other metadata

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

### Requirement: Exported selection and order
An export SHALL contain the TOP N photos as ranked when it starts, without the photos the user removed. File names SHALL start with the rank and keep the original name, unless the user chose to keep the original file names.

#### Scenario: Ranked photos
- **WHEN** the TOP 2 are `b.heic` and `a.jpg` and they are exported with WhatsApp HD
- **THEN** the export folder contains `001_b.jpg` and `002_a.jpg`

#### Scenario: Changes during an export
- **WHEN** the user changes the weights or browses to another folder while an export is running
- **THEN** the running export is not affected

### Requirement: Only complete files are published
A photo SHALL appear under its final name only after it was written completely and checked. A failed photo MUST NOT stop the rest of the export.

#### Scenario: One photo fails
- **WHEN** one of the photos can no longer be read during an export
- **THEN** the others are exported, and the result names the failed photo and the reason

#### Scenario: Disk full
- **WHEN** the disk fills up during an export
- **THEN** no incomplete photo is left behind, and the result says how many photos were exported and how many failed

### Requirement: Export progress and stopping
The app SHALL show the progress of a running export, let the user stop it, and run one export at a time.

#### Scenario: Stopping an export
- **WHEN** the user stops an export after some photos are finished
- **THEN** the finished photos stay in the export folder, no incomplete photo is left, and the result says that the export was stopped

#### Scenario: Second export
- **WHEN** an export is requested while another one is running
- **THEN** the app refuses it and the running export continues

### Requirement: Accepted crops in exports
The WhatsApp HD profile SHALL export only the part of a photo that the user accepted as a crop, cut from the photo in its full size. The Original files profile SHALL NOT crop, and its result SHALL name the photos whose crop was not applied. A suggestion that was not accepted SHALL have no effect.

#### Scenario: Accepted crop
- **WHEN** a photo of 7728 × 5152 pixels has an accepted crop that is 1.4 times closer, and is exported with WhatsApp HD
- **THEN** the result shows only that part, with 4096 pixels on its longest side

#### Scenario: Crop smaller than the limit
- **WHEN** an accepted crop has 3909 pixels on its longest side
- **THEN** the result has that size and is not enlarged

#### Scenario: Rotated photo
- **WHEN** a photo with any of the eight EXIF orientations has an accepted crop
- **THEN** the result is upright and shows the part that the page showed

#### Scenario: RAW photo with a small preview
- **WHEN** the crop of a RAW photo would have fewer pixels from its embedded preview than the profile allows, and developing it gives more
- **THEN** the photo is developed, and the result shows the part that the page showed

#### Scenario: Original files
- **WHEN** a photo with an accepted crop is exported as an original file
- **THEN** the copy has the same content as the original, and the result says that its crop was not applied

#### Scenario: Crop changed during an export
- **WHEN** the user accepts or undoes a crop while an export is running
- **THEN** the running export is not affected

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

### Requirement: Accepted brighter versions in exports
The WhatsApp HD profile SHALL export the brighter version of a photo if the user accepted it, made from the photo in its full size. The Original files profile SHALL NOT brighten, and its result SHALL name the photos to which this was not applied. A suggestion that was not accepted SHALL have no effect.

#### Scenario: Accepted
- **WHEN** a photo with an accepted brighter version is exported with WhatsApp HD
- **THEN** the result looks as the page showed it, and has the same size as without it

#### Scenario: With a crop
- **WHEN** a photo has an accepted crop and an accepted brighter version
- **THEN** the result shows only the accepted part, and is brighter

#### Scenario: Rotated photo with a wide colour profile
- **WHEN** a photo with any of the eight EXIF orientations and a Display P3 profile has an accepted brighter version
- **THEN** the result is upright and in sRGB, and as bright as the page showed it

#### Scenario: Original files
- **WHEN** a photo with an accepted brighter version is exported as an original file
- **THEN** the copy has the same content as the original, and the result says that it was not brightened

#### Scenario: Photo changed since
- **WHEN** a photo was edited after its brighter version was accepted
- **THEN** it is exported without brightening, and the result says so

#### Scenario: Changed during an export
- **WHEN** the user accepts or undoes a brighter version while an export is running
- **THEN** the running export is not affected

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
