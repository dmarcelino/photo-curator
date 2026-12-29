# Spec Delta

## MODIFIED Requirements

### Requirement: God Mode ends in Finish
After ranking, God Mode SHALL go on to Finish, and look for improvements there if any are switched on. It SHALL NOT accept an improvement or start an export.

#### Scenario: Without improvements
- **WHEN** God Mode runs and no improvement is switched on
- **THEN** it ends in Finish, with the TOP N ready for the export

#### Scenario: With suggestions for crops
- **WHEN** God Mode runs with suggestions for crops switched on
- **THEN** it ends in Finish with the suggestions, and no crop is accepted

#### Scenario: Missing model
- **WHEN** an improvement is switched on and a model file it needs is missing or damaged
- **THEN** God Mode starts nothing, and Finish says so and how to repair it

#### Scenario: Stopped in Finish
- **WHEN** the user stops God Mode while it looks for improvements
- **THEN** the TOP N is complete and can be exported

#### Scenario: Nothing to rank
- **WHEN** Rank finds no photo that can be selected
- **THEN** God Mode ends in Rank, which says so
