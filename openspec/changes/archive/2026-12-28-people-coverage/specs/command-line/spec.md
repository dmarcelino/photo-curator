# Spec Delta

## ADDED Requirements

### Requirement: Run with People Coverage
The command `run` SHALL offer People Coverage and how alike two faces must be, with the same limits and defaults as the page. The result SHALL say how many people were found, how many are covered and how many are not.

#### Scenario: Someone is not covered
- **WHEN** a run with People Coverage finishes and two people are not covered
- **THEN** the message and the JSON document say how many are not covered, and the exit code is the same as without People Coverage

#### Scenario: Same selection as the page
- **WHEN** the same folder is processed with God Mode and with `run`, both with People Coverage and the same settings
- **THEN** both select the same photos in the same order

#### Scenario: How alike without People Coverage
- **WHEN** the user sets how alike faces must be, but doesn't switch People Coverage on
- **THEN** the command stops at once, explains that the option has no effect alone, and the exit code is 2

## MODIFIED Requirements

### Requirement: Refusals before the work starts
The command `run` SHALL check its options, the photo folder and the output folder before it measures any photo. With People Coverage, it SHALL also check that people recognition can be used.

#### Scenario: Output folder inside the photo folder
- **WHEN** the output folder is the photo folder or lies inside it
- **THEN** the command stops at once, explains why, and writes nothing

#### Scenario: Photo folder that doesn't exist
- **WHEN** the photo folder doesn't exist
- **THEN** the command stops at once and names the folder

#### Scenario: People recognition is not installed
- **WHEN** the user runs the command with People Coverage and the model files are missing or damaged
- **THEN** the command stops at once, names the command that installs them, and the exit code is 1
