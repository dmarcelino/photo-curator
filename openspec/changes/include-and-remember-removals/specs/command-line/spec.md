# Spec Delta

## MODIFIED Requirements

### Requirement: Same settings and results as the page
The command `run` SHALL offer the page's settings for the date range, strictness, adaptive thresholds, quality rescue, similarity, file type, RAW+JPG pairs, weights, TOP N, export profile and original file names, with the same defaults and the same limits, and SHALL apply the tiers that the user set by hand and the photos that the user included or removed on the page.

#### Scenario: Default settings
- **WHEN** the same folder is processed with God Mode and with `run`, both with default settings
- **THEN** both select the same photos in the same order

#### Scenario: Manual marks
- **WHEN** the user marked a photo blurry on the page and then uses `run` on that folder
- **THEN** the photo is not selected

#### Scenario: The same limits
- **WHEN** a value for strictness, similarity, a weight, TOP N, the file type or the RAW+JPG pairs is one that the page's controls can't be set to
- **THEN** `run` refuses it with exit code 2, before it opens any photo
- **AND** the page's server refuses the same value in a request

#### Scenario: Included and removed photos
- **WHEN** the user included one photo and removed another on the page, and then uses `run` on that folder
- **THEN** `run` selects the photos that God Mode selects, with the included photo and without the removed one

## ADDED Requirements

### Requirement: Run says what the user decided
The message of `run` SHALL say how many of the selected photos the user included, how many photos the user removed, and how many included photos could not be selected, each only if there are any. The result SHALL say for every photo whether the user included or removed it.

#### Scenario: Decisions in the message
- **WHEN** a run selects two photos that the user included and leaves out one that the user removed
- **THEN** its message says that two photos were included and one was removed by the user

#### Scenario: No decisions
- **WHEN** the user decided nothing about the photos of the folder
- **THEN** the message says nothing about included or removed photos

#### Scenario: Included photo of another file type
- **WHEN** an included photo is not of the file type that the run asks for
- **THEN** the message says that one included photo could not be selected

### Requirement: Original file names in run
The command `run` SHALL have the option `--original-names`, which exports the photos under their original file names, as the switch in Finish does. Without `--output`, it SHALL change nothing.

#### Scenario: Exported with original names
- **WHEN** `run` exports with `--original-names`
- **THEN** no exported file name starts with the rank, and the record of the run says that the option was on

#### Scenario: Same name twice
- **WHEN** two selected photos would get the same name
- **THEN** the second one gets a number after its name, and the list "Good to know" says so
