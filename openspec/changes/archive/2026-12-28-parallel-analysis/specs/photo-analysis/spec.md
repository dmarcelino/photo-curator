# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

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
