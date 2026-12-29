# Spec Delta

## MODIFIED Requirements

### Requirement: Missing people recognition
If People Coverage is on and people recognition is not installed or damaged, the app SHALL say so before it measures any photo, and SHALL NOT continue with the standard selection instead. The page SHALL offer the installation there.

#### Scenario: Not installed
- **WHEN** the user switches People Coverage on in Rank and people recognition is not installed
- **THEN** the page offers to install it, and starts neither a run nor a download by itself

#### Scenario: Installed from Rank
- **WHEN** the user installs it there and it finishes
- **THEN** People Coverage is still switched on, and the user can start Rank or God Mode without another step

#### Scenario: On the command line
- **WHEN** `run` is used with People Coverage and people recognition is not installed
- **THEN** it names the command that installs it, and starts neither a run nor a download
