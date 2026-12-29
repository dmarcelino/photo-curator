# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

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
