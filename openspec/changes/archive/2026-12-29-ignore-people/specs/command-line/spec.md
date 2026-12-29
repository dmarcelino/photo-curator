# Spec Delta

## MODIFIED Requirements

### Requirement: Removing people recognition
The command `models remove people` SHALL delete the model files, all saved face data, including which faces are ignored, and the face thumbnails, and nothing else.

#### Scenario: Remove
- **WHEN** the user runs the command after using People
- **THEN** it says what was deleted, the tiers set by hand and other measurements are kept, and the exit code is 0

#### Scenario: Nothing to remove
- **WHEN** people recognition was never installed or used
- **THEN** the command says so and ends with 0

### Requirement: Run with People Coverage
The command `run` SHALL offer People Coverage and how alike two faces must be, with the same limits and defaults as the page, and SHALL ignore the people whom the user ignored on the page. The result SHALL say how many people were found, how many are covered, how many are not, and how many are ignored.

#### Scenario: Someone is not covered
- **WHEN** a run with People Coverage finishes and two people are not covered
- **THEN** the message and the JSON document say how many are not covered, and the exit code is the same as without People Coverage

#### Scenario: Same selection as the page
- **WHEN** the same folder is processed with God Mode and with `run`, both with People Coverage and the same settings
- **THEN** both select the same photos in the same order

#### Scenario: How alike without People Coverage
- **WHEN** the user sets how alike faces must be, but doesn't switch People Coverage on
- **THEN** the command stops at once, explains that the option has no effect alone, and the exit code is 2

#### Scenario: People ignored on the page
- **WHEN** the user ignored three of 15 people on the page and then uses `run` with People Coverage on that folder with the same settings
- **THEN** no photo is chosen for these three, and the result says that 15 people were found and three are ignored
