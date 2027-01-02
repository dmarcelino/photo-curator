# Spec Delta

## MODIFIED Requirements

### Requirement: Run with People Coverage
The command `run` SHALL offer People Coverage, with the number of photos of each person, and how alike two faces must be, with the same limits and defaults as the page, and SHALL ignore the people whom the user ignored on the page. The result SHALL say how many people were found, how many are covered, how many are not, and how many are ignored, and with a number of 2 or more how many appear at least that often.

#### Scenario: Someone is not covered
- **WHEN** a run with People Coverage finishes and two people are not covered
- **THEN** the message and the JSON document say how many are not covered, and the exit code is the same as without People Coverage

#### Scenario: Same selection as the page
- **WHEN** the same folder is processed with God Mode and with `run`, both with People Coverage and the same settings
- **THEN** both select the same photos in the same order

#### Scenario: How alike without People Coverage
- **WHEN** the user sets how alike faces must be, but doesn't switch People Coverage on, or sets it to 0
- **THEN** the command stops at once, explains that the option has no effect alone, and the exit code is 2

#### Scenario: People ignored on the page
- **WHEN** the user ignored three of 15 people on the page and then uses `run` with People Coverage on that folder with the same settings
- **THEN** no photo is chosen for these three, and the result says that 15 people were found and three are ignored

#### Scenario: A number
- **WHEN** the user runs the command with `--people-coverage 3`, and 9 of 12 people appear at least 3 times
- **THEN** the selection is the one of the page with 3, and the message and the JSON document say that it is so for 9 people

#### Scenario: Without a number
- **WHEN** the option is the last one, or another option follows it
- **THEN** it means 2

#### Scenario: The folder directly after the option
- **WHEN** the user runs `run --people-coverage PHOTOS`
- **THEN** the command stops with exit code 2 before it measures anything, and says that `PHOTOS` is not a whole number from 0 to 10
