# Spec Delta

## MODIFIED Requirements

### Requirement: One range for all steps
Dedup, Rank and People SHALL use the range of the last complete Cull of the folder. Without one, Rank SHALL use the range of the Dedup that it builds on, and otherwise each step SHALL use the selected range. Rank builds on a Dedup only if that Dedup still fits, which includes that it was made with the same file type and RAW+JPG setting. These steps SHALL show which range they use.

#### Scenario: God Mode
- **WHEN** the user selects a range and starts God Mode
- **THEN** all steps use it, and Finish shows and exports only photos in the range

#### Scenario: Without Cull
- **WHEN** the user selects a range and starts Rank for a folder that was never culled
- **THEN** only the photos in the range are ranked

#### Scenario: Stopped Cull
- **WHEN** the user stops Cull, selects another range and starts Dedup
- **THEN** Dedup uses the range that is selected now

#### Scenario: A Dedup that Rank doesn't build on
- **WHEN** a folder was never culled, Dedup ran with the range of one session, and the user selects another session and starts Rank with another file type
- **THEN** Rank uses the range that is selected now, because it doesn't build on that Dedup
- **AND** with the file type that Dedup had, Rank uses the range of that Dedup, as before
