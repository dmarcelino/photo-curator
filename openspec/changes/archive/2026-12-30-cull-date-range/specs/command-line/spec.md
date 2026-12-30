# Spec Delta

## ADDED Requirements

### Requirement: Date range in run
The command `run` SHALL offer a start and an end for when the photos were taken, each as a date or as a date with a time. Either one SHALL be usable alone. A date without a time SHALL mean the whole day. The run SHALL skip photos outside the range and photos without a date.

#### Scenario: One day
- **WHEN** the user gives the same date as start and end
- **THEN** all photos of that day can be selected, and no others

#### Scenario: Only a start
- **WHEN** the user gives only a start with a time
- **THEN** all photos from that minute on can be selected

#### Scenario: Same selection as the page
- **WHEN** the same folder is processed with God Mode and with `run`, both with the same range and otherwise default settings
- **THEN** both select the same photos in the same order

#### Scenario: Result and record
- **WHEN** a run with a range finishes
- **THEN** the message says how many photos were outside the dates, and the JSON document and the record have the range

#### Scenario: Without the options
- **WHEN** neither is given
- **THEN** the run works on the whole folder, also on photos without a date

### Requirement: Wrong or empty date range in run
The command `run` SHALL refuse a date that it can't understand and a start after the end, before it opens any photo. If no photo is in the range, it SHALL say so and measure nothing.

#### Scenario: Not a date
- **WHEN** the user gives 2026-13-40 as the start
- **THEN** the command names the value and shows how to write a date, and the exit code is 2

#### Scenario: Start after the end
- **WHEN** the start is after the end
- **THEN** the command says so, and the exit code is 2

#### Scenario: Nothing in the range
- **WHEN** no photo in the folder was taken in the range
- **THEN** the message says so, no photo is measured, and the exit code is 1

## MODIFIED Requirements

### Requirement: Same settings and results as the page
The command `run` SHALL offer the page's settings for the date range, strictness, adaptive thresholds, quality rescue, similarity, file type, RAW+JPG pairs, weights, TOP N and export profile, with the same defaults, and SHALL apply the tiers that the user set by hand.

#### Scenario: Default settings
- **WHEN** the same folder is processed with God Mode and with `run`, both with default settings
- **THEN** both select the same photos in the same order

#### Scenario: Manual marks
- **WHEN** the user marked a photo blurry on the page and then uses `run` on that folder
- **THEN** the photo is not selected
