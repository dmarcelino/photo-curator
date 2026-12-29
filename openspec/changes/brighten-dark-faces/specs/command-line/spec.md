# Spec Delta

## ADDED Requirements

### Requirement: Brighter versions in run
The command `run` SHALL apply the brighter versions that the user accepted on the page when it exports. With the option for these suggestions, it SHALL also say which selected photos have one that was not accepted. It SHALL NOT accept a suggestion.

#### Scenario: Accepted on the page
- **WHEN** the user accepted a brighter version on the page and then exports that folder with `run` and WhatsApp HD
- **THEN** the exported photo is brighter, and the result says so for this photo

#### Scenario: Suggestions
- **WHEN** a run with the option selects seven photos that have a suggestion, and the user accepted none
- **THEN** the message and the JSON document say that there are seven, the JSON document says which photos they are, and no exported photo is brightened

#### Scenario: Same suggestions as the page
- **WHEN** the same folder is processed on the page and with `run`, both with these suggestions and the same settings
- **THEN** the same photos have a suggestion

#### Scenario: Without the option
- **WHEN** the option is not given
- **THEN** nothing is measured for these suggestions, and accepted brighter versions still apply

#### Scenario: People recognition is not installed
- **WHEN** the option is given and people recognition is missing or damaged
- **THEN** the command stops before it measures any photo, names the command that installs it, and the exit code is 1
