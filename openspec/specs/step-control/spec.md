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
When the app refuses a start because a step runs, the page SHALL open that step, show its progress and its Stop button, and say why nothing was started. It SHALL then show the app's options in its controls and use them, in place of its own. When the step ends, it SHALL show the results and the options as the app has them. If the step ran for another folder than the one that is chosen on the page, it SHALL instead go back to what belongs to the chosen folder.

#### Scenario: Reloaded page
- **WHEN** Cull runs, and the user reloads the page
- **THEN** the page shows the progress of the running Cull and a Stop button, without a press on Start
- **AND** pressing it stops the Cull

#### Scenario: The same step in a second window
- **WHEN** Cull runs, and the user chooses the folder and presses Start in Cull in a second window, which was open before Cull started
- **THEN** that window shows the progress of the running Cull and a Stop button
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
- **WHEN** the app looks for improvements in a TOP 20 with suggestions for crops, and a window whose controls say 50 and no suggestions follows the search until it ends
- **THEN** its controls say 20 and suggestions for crops
- **AND** the page shows the 20 photos with their suggestions, and an export from there exports these 20

#### Scenario: An option is changed meanwhile
- **WHEN** a second window follows a Rank, and the user changes TOP N from 20 to 10 in the window that started it
- **THEN** when Rank ends, the second window shows 10 as TOP N, and the 10 photos

#### Scenario: An option is changed just when the step ends
- **WHEN** a window follows a Rank, and TOP N is changed in either window at the moment when Rank ends
- **THEN** the window that followed shows as many photos as its TOP N says

#### Scenario: Changed in the window that follows
- **WHEN** a window follows a search for improvements, and the user switches a suggestion off in that window
- **THEN** the app has that, and when the search ends the window still shows the switch off

#### Scenario: How alike, changed in the window that follows
- **WHEN** a window follows People, and the user moves the slider for how alike faces must be in that window
- **THEN** the slider stays there when People ends, and the other options are those of the app

#### Scenario: The options can't be read
- **WHEN** the app refuses a start because a step runs, and then doesn't answer when the page asks for its options, three times in a row
- **THEN** the page doesn't follow the step, says that the connection was lost, and shows the Start button
- **AND** it doesn't send the options that it had before

#### Scenario: The options can't be read at the end
- **WHEN** the page follows a search for improvements, and the app doesn't answer when the page asks for its options at the end
- **THEN** the page doesn't send the options that it took when it began to follow

#### Scenario: Rank without People Coverage
- **WHEN** the page follows a Rank that was started without People Coverage
- **THEN** the People tab doesn't treat the folder as searched for faces, also if People Coverage was switched on after Rank started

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
When the page gets no usable answer to a start, because the app answered with an error that is not a refusal or the connection failed, it SHALL say that the step couldn't be started, and SHALL go back to what it shows after a refusal, with the Start button. When it can't get the progress of the step it follows three times in a row, it SHALL say that the connection was lost, stop asking, and show the Start button. The page SHALL NOT claim results that it didn't get.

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
- **THEN** after three attempts, the second one a second after the first and the third two seconds later, the page says that the connection was lost, and the button says Start
- **AND** the page doesn't show the step as finished

#### Scenario: The app doesn't answer in time
- **WHEN** the page follows a running step, and three answers in a row take longer than about 10 seconds each
- **THEN** the page says that the connection was lost, and the button says Start

#### Scenario: One request fails
- **WHEN** the page follows a running step, one request for the progress fails or gets an answer that the page can't read, and the next one succeeds
- **THEN** the page goes on following the step, says nothing, and shows the progress and the photos as if no request had failed

#### Scenario: Two requests fail
- **WHEN** two requests for the progress fail in a row, and the third one succeeds
- **THEN** the page goes on following the step, and a later failure counts as the first again

#### Scenario: The step still runs
- **WHEN** the page gave up following a step that still runs in the app, and the user presses Start
- **THEN** the app refuses the start, and the page follows the running step, as after any refusal

#### Scenario: Command line
- **WHEN** `python -m curator run` processes a folder
- **THEN** none of this applies, because the command doesn't use the page or its connection

### Requirement: The app says what it holds
The app SHALL answer `GET /api/state` with what it holds for the page: the chosen folder (`folder`), the step that runs (`running`) and the folder it was started for (`running_folder`), the folder of the last ranking (`ranked_folder`), and the options of the selection (`options`: `weights`, `topn`, `people_coverage`, `suggest_crops`, `suggest_brighter`, `alike`). What doesn't exist SHALL be `null`. Asking SHALL change nothing that the app holds.

#### Scenario: Nothing was done yet
- **WHEN** the app was just started, and the page asks what it holds
- **THEN** the folder, the running step, its folder and the ranked folder are `null`, and the options have their defaults

#### Scenario: A step runs
- **WHEN** Cull runs for a folder, and the page asks
- **THEN** the answer names Cull as the running step, and that folder as its folder

#### Scenario: The step has ended
- **WHEN** the step has ended, in whatever way, and the page asks
- **THEN** the running step and its folder are `null`

#### Scenario: After Rank
- **WHEN** a folder was ranked with a TOP 20 and People Coverage, and the page asks
- **THEN** the answer names that folder as the ranked one, and the options say 20 and People Coverage

#### Scenario: Another folder was chosen since
- **WHEN** a folder was ranked, and the user then chose another one with Browse
- **THEN** the chosen folder is the new one, and the ranked folder is still the one before

#### Scenario: A refused start
- **WHEN** Cull runs, and a start of Rank for another folder with other options was refused
- **THEN** the answer is the same as before that start

#### Scenario: Asking changes nothing
- **WHEN** the page asks several times, also while a step runs and after photos were removed from the TOP N
- **THEN** the chosen folder, the options, the last ranking, the removed photos and the running step are as before

#### Scenario: Another website
- **WHEN** a request for what the app holds has the address of another website in `Origin` or in `Host`
- **THEN** the answer is 403, as for every other request

#### Scenario: Command line
- **WHEN** `python -m curator run` processes a folder while the app runs
- **THEN** the answer doesn't change, because the command has no part in what the app holds for the page

### Requirement: Cull or Dedup replaces the ranking
Once Cull or Dedup was started again for the folder of the last ranking, the app SHALL answer `null` as the ranked folder, until Rank has made a new ranking.

#### Scenario: Cull or Dedup after Rank
- **WHEN** a folder was ranked, and the user then starts Cull or Dedup again for the same folder
- **THEN** the ranked folder is `null`, from the start of that step on and also when it has ended
- **AND** it is that folder again after the next Rank

#### Scenario: Another folder
- **WHEN** a folder was ranked, and the user then runs Cull for another one
- **THEN** the ranked folder is still the one before

#### Scenario: A refused start
- **WHEN** a folder was ranked, and a start of Cull for it is refused
- **THEN** the ranked folder is still that folder

### Requirement: A loaded page shows what the app holds
When the page is loaded, it SHALL choose the folder that the app holds, and SHALL show the app's options of the selection in its controls and use them. If a step runs, it SHALL open that step with its progress and its Stop button. If none runs and the chosen folder is ranked, it SHALL open Rank with the last ranking, without the photos that the user removed. Otherwise it SHALL open Cull. Loading the page SHALL NOT change the options, the ranking or the removed photos.

#### Scenario: Reload when nothing runs
- **WHEN** the user chose a folder with Browse, set TOP N to 20 and switched People Coverage on, and reloads the page
- **THEN** the folder field has that folder, and its dates are read
- **AND** Rank shows 20 as TOP N and People Coverage switched on, and the page opens Cull, because nothing is ranked

#### Scenario: Reload during a step
- **WHEN** Rank runs, and the user reloads the page
- **THEN** the page opens Rank and shows its progress and a Stop button, without a press on Start
- **AND** pressing Stop stops the Rank, and when it ends the page shows its results and the Start button

#### Scenario: Reload after Rank
- **WHEN** a folder is ranked with a TOP 20, the user removed two photos in Rank, and reloads the page
- **THEN** the page opens Rank with the same 20 photos as before the reload, without the two
- **AND** it says that two photos are removed, and "restore all" brings them back

#### Scenario: Reload after another Cull
- **WHEN** a folder is ranked, the user runs Cull again with another strictness, and reloads the page
- **THEN** the page opens Cull, and Rank and Finish are empty, as they were before the reload

#### Scenario: Reload after removing in Finish
- **WHEN** the user removed one of the TOP 20 in Finish, and reloads the page
- **THEN** Rank and Finish show the other 19, and an export from Finish has those 19

#### Scenario: Reload after accepting a crop
- **WHEN** the user accepted a crop in Finish, reloads the page and opens Finish
- **THEN** the photo is shown cropped, and the switch for suggestions is as it was

#### Scenario: The chosen folder is not the ranked one
- **WHEN** a folder was ranked, the user chose another one with Browse, and reloads the page
- **THEN** the page has the other folder and opens Cull, and shows nothing of the ranked folder as if it were of the chosen one

#### Scenario: The step runs for another folder
- **WHEN** Cull runs for one folder, the user chose another one with Browse in a second window, and reloads that window
- **THEN** the page has the chosen folder, follows the Cull, and names its folder
- **AND** when it ends, the page shows nothing of the other folder as if it were of the chosen one

#### Scenario: A folder that was only typed
- **WHEN** the user typed the path of a folder, started nothing for it, and reloads the page
- **THEN** the page has the folder that the app holds from the last Browse or start, or none

#### Scenario: Back in the browser's history
- **WHEN** the user set TOP N to 20, opens another address and goes back, and the browser loads the page again
- **THEN** the controls show what the app holds, and not values that the browser remembers from before

#### Scenario: A second window
- **WHEN** a folder is ranked in one window, and the user opens the page in a second one
- **THEN** the second window shows the same folder, options and TOP N

#### Scenario: The app doesn't answer
- **WHEN** the page is loaded and gets no usable answer about what the app holds three times in a row
- **THEN** it says so, opens Cull without a folder and with the defaults, and Start can be used

#### Scenario: One request fails while the page is loaded
- **WHEN** the first request about what the app holds fails, and the next one succeeds
- **THEN** the page shows what the app holds, and says nothing

#### Scenario: Command line
- **WHEN** `python -m curator run` has processed a folder, and the page is loaded
- **THEN** the page shows nothing of that run, because the command has no part in what the app holds for the page

### Requirement: The page sends no options before it has those of the app
Before the page has taken the app's options, it SHALL send none. An action that needs them, such as a change, a start, God Mode or an export, SHALL wait for them, or ask for them again if that failed before. If the app still doesn't answer, the page SHALL send nothing and say that the action couldn't be done. What the user changed on the page meanwhile SHALL stay, on top of the app's values.

#### Scenario: Changed before the page has the options
- **WHEN** the app holds a TOP 9 and its own weights, and the user switches suggestions for brighter faces on while the page is loaded and has no answer yet
- **THEN** the page sends nothing until it has the answer
- **AND** the app then still has the TOP 9 and its weights, and the suggestions are on

#### Scenario: One weight is changed before the page has the options
- **WHEN** the user moves the slider of one weight while the page has no answer yet
- **THEN** that weight is as the user set it, and the other four are those of the app

#### Scenario: The options couldn't be read
- **WHEN** the page got no answer about what the app holds, and the user changes an option or presses Start or God Mode
- **THEN** the page asks again, and goes on with the app's options and that change if it gets an answer
- **AND** if it gets none again, it sends neither options nor a start, and says what couldn't be done

#### Scenario: Command line
- **WHEN** `python -m curator run` processes a folder
- **THEN** none of this applies, because the command takes its settings only from its options

### Requirement: A time limit for the page's requests
The page SHALL count an answer that takes longer than about 10 seconds as a request that failed: for the progress of a step, an export and a download, for a change that it saves, and for what God Mode asks before its first step. It SHALL NOT limit the start of a step, which can wait for a model, nor the dialogs that choose a folder, nor the deletion of face data.

#### Scenario: The app takes too long
- **WHEN** the page follows a step, and an answer about its progress doesn't arrive within about 10 seconds
- **THEN** the page counts it as a request that failed, and asks again

#### Scenario: A start that waits for a model
- **WHEN** the user starts Rank with People Coverage, and loading the model takes longer than 10 seconds
- **THEN** the page waits for the answer, and follows Rank then

#### Scenario: A folder dialog that stays open
- **WHEN** the user presses Browse and chooses a folder after a minute
- **THEN** the page has that folder

#### Scenario: A change that gets no answer
- **WHEN** the user removes a photo from the TOP N, and the app doesn't answer within about 10 seconds
- **THEN** the page says that this couldn't be saved, and shows the photos as before

#### Scenario: God Mode asks and gets no answer
- **WHEN** the user starts God Mode with People Coverage switched on, and the app doesn't answer within about 10 seconds
- **THEN** God Mode starts nothing and says that it couldn't be started, and both buttons can be used again

#### Scenario: Command line
- **WHEN** `python -m curator run` processes a folder
- **THEN** none of this applies, because the command sends no requests

### Requirement: An export or a download that can no longer be followed
When the page can't get the progress of an export, or of the download for People, three times in a row, it SHALL say that the connection was lost and stop asking. It SHALL NOT show the export or the download as done. One failed request alone SHALL change nothing. When the app refuses an export because one runs, the page SHALL follow the running one.

#### Scenario: Connection lost during an export
- **WHEN** an export runs, and the app is closed
- **THEN** after three attempts the page says that the connection was lost, and no longer shows "Stop export"
- **AND** it doesn't say where the photos were saved

#### Scenario: One request fails during an export
- **WHEN** an export runs, one request for its progress fails, and the next one succeeds
- **THEN** the page goes on following the export, and says nothing

#### Scenario: The export still runs
- **WHEN** the page gave up following an export that still runs in the app, and the user presses Export
- **THEN** the app refuses a second export, and the page follows the running one to its end

#### Scenario: Connection lost during a download
- **WHEN** the download for People runs, and the page can't get its progress three times in a row
- **THEN** the page says that the connection was lost and stops asking
- **AND** opening People or Rank again asks the app again, and shows the download if it still runs

#### Scenario: Reload during an export
- **WHEN** an export runs, and the user reloads the page
- **THEN** the page shows its progress and "Stop export", as before

### Requirement: Stop before the start is answered
When the user presses Stop before the app has answered the start of a step, the page SHALL show that it is stopping, and SHALL send the request to stop as soon as the app has accepted the start. If the start gets no answer, the page SHALL ask whether that step now runs for its folder, and send the request only then. If the start is refused, it SHALL send none.

#### Scenario: Stop right after Start
- **WHEN** the user presses Start and then Stop before the app has answered
- **THEN** the button says that it is stopping, and the step ends as `stopped` soon after the app has accepted the start

#### Scenario: Stop while a model is loaded
- **WHEN** the user starts Rank with People Coverage, and presses Stop while the app loads the model and has not answered yet
- **THEN** Rank ends as `stopped` once the model is loaded

#### Scenario: The answer is lost
- **WHEN** the user presses Start and then Stop, and the app accepts the start, but the page doesn't get the answer
- **THEN** the page finds that the step runs, sends the request to stop, and shows that the step was stopped

#### Scenario: The start never arrived
- **WHEN** the user presses Start and then Stop, and the connection fails before the app gets the start
- **THEN** the page says that the step couldn't be started, and stops nothing, also if another step runs

#### Scenario: The start is refused
- **WHEN** the user presses Start and then Stop, and the app refuses the start because a model is missing
- **THEN** the page says why nothing was started, stops nothing, and the button says Start

#### Scenario: Another step runs
- **WHEN** Dedup runs in one window, and the user presses Start and then Stop in Dedup in a second one before the app has answered
- **THEN** the second window follows the running Dedup, and doesn't stop it
- **AND** a press on Stop after that stops it

#### Scenario: God Mode
- **WHEN** the user stops God Mode before the app has answered the start of its first step
- **THEN** that step ends as `stopped`, and God Mode starts no further step
