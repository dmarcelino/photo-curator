# Spec Delta

## ADDED Requirements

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
