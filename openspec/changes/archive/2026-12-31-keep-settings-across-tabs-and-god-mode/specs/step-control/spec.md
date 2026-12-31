# Spec Delta

## ADDED Requirements

### Requirement: A step runs with the settings that the user set
A step that the page starts SHALL run with the settings that the user set on the page: for Cull the strictness, adaptive thresholds and quality rescue, and for Dedup the similarity threshold. Opening another step and coming back SHALL NOT change them, and the controls SHALL show them. God Mode SHALL run Cull and Dedup with them. A setting that the user never changed SHALL have its default. The settings SHALL last until the page is loaded again, which SHALL bring back the defaults.

#### Scenario: Change of tab
- **WHEN** the user sets strictness 1.3 in Cull, opens Dedup, and opens Cull again
- **THEN** Cull shows strictness 1.3, and a Cull that is started then runs with 1.3

#### Scenario: The switches
- **WHEN** the user switches adaptive thresholds and quality rescue off, opens another step, and opens Cull again
- **THEN** both are still off, and a Cull that is started then runs without them

#### Scenario: God Mode
- **WHEN** the user sets strictness 1.3 in Cull and similarity 0.90 in Dedup, and starts God Mode
- **THEN** Cull runs with strictness 1.3, and Dedup with similarity 0.90
- **AND** each step shows these values while it runs

#### Scenario: God Mode started from another tab
- **WHEN** the user sets strictness 1.3 in Cull, opens Rank, and starts God Mode there
- **THEN** Cull runs with strictness 1.3

#### Scenario: Nothing was changed
- **WHEN** the user starts God Mode without having changed a setting
- **THEN** Cull runs with strictness 1.0, adaptive thresholds and quality rescue, and Dedup with similarity 0.80

#### Scenario: Back in the browser's history
- **WHEN** the user sets strictness 1.45 and switches quality rescue off in Cull, opens another address, and goes back, and the browser loads the page again
- **THEN** Cull shows strictness 1.0 and quality rescue on, and a Cull that is started then runs with these values

#### Scenario: Command line
- **WHEN** the user set strictness 1.3 on the page, and `python -m curator run` processes a folder without `--strictness`
- **THEN** the command uses its default, because it takes its settings only from its options
