# Spec Delta

## ADDED Requirements

### Requirement: A start or a connection that fails
When the page gets no usable answer to a start, because the app answered with an error that is not a refusal or the connection failed, it SHALL say that the step couldn't be started, and SHALL go back to what it shows after a refusal, with the Start button. When it can't get the progress of the step it follows several times in a row, it SHALL say that the connection was lost, stop asking, and show the Start button. The page SHALL NOT claim results that it didn't get.

#### Scenario: The app answers a start with an error
- **WHEN** the user presses Start, and the app answers with HTTP 500 and no reason that the page can read
- **THEN** the page says that the step couldn't be started
- **AND** the button says Start again, and the last results of Cull, Rank, Finish and People are shown as after a refusal

#### Scenario: The app is no longer running
- **WHEN** the user presses Start after the app was closed
- **THEN** the page says that the step couldn't be started and asks whether Photo Curator is still running, and the button says Start
- **AND** Rank and Finish, which get their photos from the app, stay empty until it answers again

#### Scenario: Connection lost during a step
- **WHEN** the page follows a running step, and the app is closed
- **THEN** after a few attempts the page says that the connection was lost, and the button says Start
- **AND** the page doesn't show the step as finished

#### Scenario: One request fails
- **WHEN** the page follows a running step, one request for the progress fails, and the next one succeeds
- **THEN** the page goes on following the step, and says nothing

#### Scenario: The step still runs
- **WHEN** the page gave up following a step that still runs in the app, and the user presses Start
- **THEN** the app refuses the start, and the page follows the running step, as after any refusal

#### Scenario: Command line
- **WHEN** `python -m curator run` processes a folder
- **THEN** none of this applies, because the command doesn't use the page or its connection
