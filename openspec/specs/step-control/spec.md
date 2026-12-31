# step-control Specification

## Purpose
Starts, stops and ends the steps that the page runs (Cull, Dedup, Rank, Finish and People) in one way, so that only one of them runs at a time, a request to stop is never lost, and the page knows how a step ended without reading the text of its status.

## Requirements

### Requirement: One step at a time
While one of Cull, Dedup, Rank, Finish or People runs, the app SHALL refuse to start any of them, also the same one, with HTTP 409. The answer SHALL have a reason (`error`), the step that runs (`running`) and its folder (`folder`). A refused start SHALL change nothing that the app remembers, including the chosen folder, the options and the recent folders, and SHALL NOT disturb the running step.

#### Scenario: Another step
- **WHEN** Cull runs, and a request asks to start Rank for another folder
- **THEN** the answer is 409 and names Cull and the folder that is culled
- **AND** the chosen folder, the options, the last ranking and the recent folders are as before, and Cull goes on

#### Scenario: The same step
- **WHEN** Dedup runs, and a request asks to start Dedup
- **THEN** the answer is 409, and the running Dedup goes on with its settings

#### Scenario: Search while Rank runs
- **WHEN** Rank runs, and a request asks to look for improvements
- **THEN** the answer is 409, and no search starts

#### Scenario: After the step
- **WHEN** the running step has ended, in whatever way, and a step is started
- **THEN** it starts

#### Scenario: Command line
- **WHEN** `python -m curator run` processes a folder while the page runs a step
- **THEN** the command is not refused, because it doesn't start steps through the page and has no part in its session

### Requirement: Export, installing and reading dates are independent
An export, the installation of the model for People and reading the dates of a folder SHALL NOT be refused because a step runs, and a step SHALL NOT be refused because one of them runs.

#### Scenario: Export during a step
- **WHEN** People runs, and an export of the TOP N is requested
- **THEN** the export starts, and People goes on

#### Scenario: Step during an export
- **WHEN** an export runs, and Cull is started
- **THEN** Cull starts, and the export goes on

#### Scenario: Dates of another folder
- **WHEN** Cull runs, and the dates of another folder are asked for
- **THEN** they are read, and Cull goes on

#### Scenario: Installing during a step
- **WHEN** Cull runs, and the user installs the model for People
- **THEN** the download starts, and Cull goes on

### Requirement: The page follows the running step
When the app refuses a start because a step runs, the page SHALL open that step, show its progress and its Stop button, and say why nothing was started. When the step ends, it SHALL show the results as the app has them, and SHALL NOT replace the app's options with its own for that. If the step ran for another folder than the one that is chosen on the page, it SHALL instead go back to what belongs to the chosen folder.

#### Scenario: Reloaded page
- **WHEN** Cull runs, the user reloads the page, chooses the folder and presses Start
- **THEN** the page shows the progress of the running Cull and a Stop button
- **AND** pressing it stops the Cull

#### Scenario: Another step is open
- **WHEN** Rank runs, and the user presses Start in Cull in a second window
- **THEN** that window opens Rank, with its progress and its Stop button

#### Scenario: The running step ends
- **WHEN** the page follows a step after a refusal, and the step ends
- **THEN** the page shows its results and its final status, and the button no longer says Stop

#### Scenario: The running step is for another folder
- **WHEN** the user has chosen one folder and presses Start, while Cull, Dedup, Rank, Finish or People runs for another one
- **THEN** the page names the other folder and follows the step
- **AND** when it ends, the page shows nothing of the other folder as if it were of the chosen one

#### Scenario: Other options
- **WHEN** the app looks for improvements in a TOP 20 with suggestions for crops, and a reloaded page, with its options as at the start, follows the search until it ends
- **THEN** the page shows the 20 photos with their suggestions, and an export from there exports these 20

#### Scenario: Rank without People Coverage
- **WHEN** the page follows a Rank that was started without People Coverage
- **THEN** the People tab doesn't treat the folder as searched for faces, also if People Coverage is on in this page

### Requirement: How a step ended
The progress of Cull, Dedup, Rank, Finish and People SHALL say in a field `outcome` how the step ended: `finished` when it ran to its end, `stopped` when it ended because of a request to stop, and `failed` when an error ended it. Before the step has run and while it runs, the field SHALL be `null`. The texts of the status SHALL stay as they are.

#### Scenario: Finished
- **WHEN** a step runs to its end
- **THEN** its progress has `outcome` `finished`, and is no longer running

#### Scenario: Stopped
- **WHEN** the user stops a step while it processes photos
- **THEN** its progress has `outcome` `stopped`, and its status begins with "Stopped"

#### Scenario: Failed
- **WHEN** an error ends a step, for example because a measurement can't be saved
- **THEN** its progress has `outcome` `failed`, is no longer running, and its status begins with "Error" and has the reason

#### Scenario: Running
- **WHEN** a step that failed before is started again
- **THEN** its `outcome` is `null` until it ends

#### Scenario: Stop that came too late
- **WHEN** the user presses Stop after the step has processed its last photo
- **THEN** the step ends with `outcome` `finished`

#### Scenario: Command line
- **WHEN** a command of the command line ends
- **THEN** it reports how it ended with its exit code and messages as before, and has no `outcome`

### Requirement: A finished step is not always complete
How a step ended SHALL NOT decide whether a later step builds on it. That SHALL depend, as before, on whether the step went through all its photos. A step that ends early because it has nothing to do SHALL end as `finished`.

#### Scenario: No photo in the selected dates
- **WHEN** Cull is started with a range of dates in which no photo was taken
- **THEN** it ends with `outcome` `finished`, and says that nothing was measured
- **AND** a Dedup or Rank that follows doesn't treat this Cull as complete

#### Scenario: Stopped after the TOP N was final
- **WHEN** the user stops Rank while it scores the photos that are left out
- **THEN** it ends with `outcome` `stopped`, and its TOP N is still the same as after a complete run

#### Scenario: Step started by hand after an incomplete Cull
- **WHEN** Cull was stopped or failed, and the user starts Dedup or Rank
- **THEN** that step uses all photos of the folder in its range, as before

### Requirement: A request to stop is never lost
A request to stop a step SHALL be kept from the moment the app has accepted the start, for each of Cull, Dedup, Rank, Finish and People: also while the app loads a model, and before the step has begun with its first photo. A request to stop from an earlier run SHALL NOT stop a new one.

#### Scenario: Stop right after Start
- **WHEN** the user starts a step and presses Stop before the step has begun with its first photo
- **THEN** the step ends as `stopped`, and doesn't go through its photos

#### Scenario: Stop while a model is loaded
- **WHEN** the user starts Rank with People Coverage, and presses Stop while the model is loaded
- **THEN** Rank ends as `stopped`

#### Scenario: Started again after a stop
- **WHEN** a step was stopped, and the user starts it again
- **THEN** it runs until it ends or the user stops it again

### Requirement: A start that is refused for another reason
When the app refuses to start a step for another reason than a running step, such as a missing model, it SHALL answer as before, SHALL leave the last results of that step as they were, and SHALL allow the next start.

#### Scenario: Missing model
- **WHEN** a folder is ranked, and the user starts Rank with People Coverage although the model can't be used
- **THEN** the app says what is missing, and the last ranking is still shown
- **AND** a step that is started next is not refused because of this one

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
