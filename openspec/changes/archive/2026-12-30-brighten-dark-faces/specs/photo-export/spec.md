# Spec Delta

## ADDED Requirements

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
