# Spec Delta

## MODIFIED Requirements

### Requirement: God Mode ends in Finish
God Mode SHALL go on to the next step only after a step that finished. After a Rank that finished, it SHALL go on to Finish, and look for improvements there if any are switched on. After a step that failed, was stopped, or that the app refused to start, God Mode SHALL stop in that step and say which step it was and why. It SHALL also stop in a step that the page couldn't start or could no longer follow, because the app answered with an error or the connection failed, and say so. It SHALL NOT accept an improvement or start an export.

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

#### Scenario: A step fails
- **WHEN** Dedup fails during God Mode, for example because a measurement can't be saved
- **THEN** God Mode stops in Dedup, starts neither Rank nor the search, and says that Dedup failed and why
- **AND** it doesn't say that God Mode is complete

#### Scenario: The search fails
- **WHEN** the search for improvements fails during God Mode
- **THEN** God Mode says that Finish failed and why, and the TOP N can still be exported

#### Scenario: Another step is running
- **WHEN** the user starts God Mode in a window that follows no step, while a step that another window started still runs
- **THEN** God Mode stops, and the page follows the running step

#### Scenario: Reloaded during God Mode
- **WHEN** God Mode runs Cull, and the user reloads the page
- **THEN** the page follows the Cull to its end, and starts no further step, because God Mode belonged to the page from before
- **AND** both buttons can be used again when the Cull has ended

#### Scenario: Nothing in the selected dates
- **WHEN** God Mode runs with a range of dates in which no photo was taken
- **THEN** every step finishes and says so, and God Mode ends in Rank as before

#### Scenario: A step can't be started
- **WHEN** God Mode starts Dedup, and the app answers with an error that is not a refusal
- **THEN** God Mode stops in Dedup, starts no further step, and says that Dedup couldn't be started
- **AND** its button no longer says Stop, and it doesn't say that God Mode is complete

#### Scenario: Connection lost during God Mode
- **WHEN** God Mode runs Cull, and the page can no longer get its progress
- **THEN** God Mode stops in Cull, says that the connection was lost, and both buttons can be used again

#### Scenario: God Mode can't ask for what it needs
- **WHEN** the user starts God Mode with People Coverage or an improvement switched on, and the app was closed, answers with an error, or doesn't answer within about 10 seconds
- **THEN** God Mode starts nothing, and the page says that it couldn't be started and asks whether Photo Curator is still running
- **AND** both buttons can be used again
