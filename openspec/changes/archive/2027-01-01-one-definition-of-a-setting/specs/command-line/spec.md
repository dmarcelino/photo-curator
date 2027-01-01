# Spec Delta

## MODIFIED Requirements

### Requirement: Same settings and results as the page
The command `run` SHALL offer the page's settings for the date range, strictness, adaptive thresholds, quality rescue, similarity, file type, RAW+JPG pairs, weights, TOP N and export profile, with the same defaults and the same limits, and SHALL apply the tiers that the user set by hand.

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
