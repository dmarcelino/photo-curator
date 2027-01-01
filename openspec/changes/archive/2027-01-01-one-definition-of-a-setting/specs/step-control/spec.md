# Spec Delta

## MODIFIED Requirements

### Requirement: One step at a time
While one of Cull, Dedup, Rank, Finish or People runs, the app SHALL refuse to start any of them, also the same one, with HTTP 409. The answer SHALL have a reason (`error`), the step that runs (`running`) and its folder (`folder`). A refused start SHALL change nothing that the app remembers, including the chosen folder, the options and the recent folders, and SHALL NOT disturb the running step. A request that is wrong by itself, because of the name of the step, the folder or the value of a setting, SHALL be refused for that reason, with 404 or 400, also while a step runs: only a request that could otherwise start a step gets the 409. Dates that can't be used are the exception, because an earlier step can replace them: while a step runs, a request with such dates gets the 409.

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

#### Scenario: An invalid setting while a step runs
- **WHEN** Cull runs, and a request asks to start Rank with a TOP N of 100000
- **THEN** the answer is 400 and says which values TOP N can have, as it does when nothing runs
- **AND** the settings are as before, and Cull goes on

#### Scenario: An invalid folder while a step runs
- **WHEN** Cull runs, and a request asks to start Dedup for a folder that doesn't exist
- **THEN** the answer is 400 and says that the folder doesn't exist

#### Scenario: An unknown step while a step runs
- **WHEN** Cull runs, and a request asks to start a step that the app doesn't have
- **THEN** the answer is 404

#### Scenario: Dates that can't be used while a step runs
- **WHEN** Cull runs, and a request asks to start Dedup with a start of the dates that is no date
- **THEN** the answer is 409, as for a request with usable dates

#### Scenario: After the step
- **WHEN** the running step has ended, in whatever way, and a step is started
- **THEN** it starts

#### Scenario: Command line
- **WHEN** `python -m curator run` processes a folder while the page runs a step
- **THEN** the command is not refused, because it doesn't start steps through the page and has no part in its session

### Requirement: A step runs with the settings that the user set
A step that the page starts SHALL run with the settings that the user set on the page: for Cull the strictness, adaptive thresholds and quality rescue, and for Dedup the similarity threshold. Opening another step and coming back SHALL NOT change them, and the controls SHALL show them. God Mode SHALL run Cull and Dedup with them. A setting that the user never changed SHALL have its default. The app SHALL hold the settings while it runs: a change on the page SHALL reach the app without a start, and a page that is loaded again SHALL show the settings that the app holds, not the defaults.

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
- **THEN** Cull shows strictness 1.45 and quality rescue off, as the app holds them, and a Cull that is started then runs with these values

#### Scenario: Reload
- **WHEN** the user sets strictness 1.3 in Cull and similarity 0.90 in Dedup, starts nothing, and reloads the page
- **THEN** Cull shows strictness 1.3 and Dedup similarity 0.90, and God Mode runs with them

#### Scenario: After the app was started again
- **WHEN** the user set strictness 1.3, closes Photo Curator, starts it again and loads the page
- **THEN** Cull shows strictness 1.0, because the app holds the settings only while it runs

#### Scenario: Command line
- **WHEN** the user set strictness 1.3 on the page, and `python -m curator run` processes a folder without `--strictness`
- **THEN** the command uses its default, because it takes its settings only from its options

### Requirement: The app says what it holds
The app SHALL answer `GET /api/state` with what it holds for the page: the chosen folder (`folder`), the step that runs (`running`) and the folder it was started for (`running_folder`), the folder of the last ranking (`ranked_folder`), and the settings (`options`: `weights`, `topn`, `people_coverage`, `suggest_crops`, `suggest_brighter`, `alike`, `strictness`, `adaptive`, `rescue`, `similarity`, `type`, `pairs`). What doesn't exist SHALL be `null`. Asking SHALL change nothing that the app holds.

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

#### Scenario: The settings of Cull and Dedup
- **WHEN** Cull was started with strictness 1.3 and without quality rescue, Dedup with similarity 0.90 and only the RAW half of a pair, and the page asks
- **THEN** the options say strictness 1.3, quality rescue off, similarity 0.90 and `raw` for the pairs

#### Scenario: A setting that was changed without a start
- **WHEN** the page sent a change of the file type to RAW only, no step was started since, and the page asks
- **THEN** the options say `raw` as the file type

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

### Requirement: A loaded page shows what the app holds
When the page is loaded, it SHALL choose the folder that the app holds, and SHALL show the app's settings in its controls and use them. If a step runs, it SHALL open that step with its progress and its Stop button. If none runs and the chosen folder is ranked, it SHALL open Rank with the last ranking, without the photos that the user removed. Otherwise it SHALL open Cull. Loading the page SHALL NOT change the settings, the ranking or the removed photos.

#### Scenario: Reload when nothing runs
- **WHEN** the user chose a folder with Browse, set TOP N to 20 and switched People Coverage on, and reloads the page
- **THEN** the folder field has that folder, and its dates are read
- **AND** Rank shows 20 as TOP N and People Coverage switched on, and the page opens Cull, because nothing is ranked

#### Scenario: Reload with other settings of Cull and Dedup
- **WHEN** the user set strictness 1.3, switched adaptive thresholds off, set similarity 0.90 and chose to keep only the JPG half of a pair, and reloads the page
- **THEN** Cull shows strictness 1.3 and adaptive thresholds off, and Dedup shows similarity 0.90 and "Keep JPG only"

#### Scenario: Reload with a file type
- **WHEN** the user chose "RAW only" in Cull, and reloads the page
- **THEN** Cull shows "RAW only" as chosen, although the page has no photos of the last Cull yet
- **AND** a Dedup that is started then uses only the RAW photos, and the page says so

#### Scenario: A file type that the photos don't have
- **WHEN** the app holds a file type of one RAW format, and a Cull that has finished shows photos that have only one RAW format or none
- **THEN** the page goes back to all types and shows all photos, and the app gets that with the next request, such as the start of Dedup
- **AND** the same holds for HEIC, if none of the photos has it

#### Scenario: A file type that the photos may still have
- **WHEN** the app holds a file type of one RAW format, and Cull still runs or was stopped, and has shown no photo with it so far
- **THEN** the page keeps the file type and shows it as chosen, because the list of photos isn't complete

#### Scenario: Another window chose a file type that the photos don't have
- **WHEN** a window shows all photos of a finished Cull, another window chose a file type that none of them has, and the first window learns of it with the answer to a request
- **THEN** the first window goes back to all types, and sends that with its next request, so the app holds all types again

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
- **THEN** the second window shows the same folder, settings and TOP N

#### Scenario: The app doesn't answer
- **WHEN** the page is loaded and gets no usable answer about what the app holds three times in a row
- **THEN** it says so, opens Cull without a folder and with the defaults, and Start can be used

#### Scenario: One request fails while the page is loaded
- **WHEN** the first request about what the app holds fails, and the next one succeeds
- **THEN** the page shows what the app holds, and says nothing

#### Scenario: Command line
- **WHEN** `python -m curator run` has processed a folder, and the page is loaded
- **THEN** the page shows nothing of that run, because the command has no part in what the app holds for the page

## ADDED Requirements

### Requirement: A photo folder that can't be used is refused
The app SHALL refuse to start a step, and to read the dates, if the request names no folder or a folder that doesn't exist. The answer SHALL be HTTP 400 with a reason as JSON. Nothing that the app holds SHALL change, and the folder SHALL NOT be added to the recent folders.

#### Scenario: A folder that doesn't exist
- **WHEN** a request asks to start Cull, Dedup, Rank or People for a folder that doesn't exist
- **THEN** the answer is 400 and says that the photo folder doesn't exist, with its name
- **AND** no step runs, and the chosen folder and the recent folders are as before

#### Scenario: No folder
- **WHEN** a request asks to start a step and names no folder
- **THEN** the answer is 400 and asks for a folder, and the app doesn't use the folder that it was started in

#### Scenario: A folder without photos
- **WHEN** a request asks to start Cull for a folder that exists and has no photos
- **THEN** the step starts and says that there are no images, as before

#### Scenario: Unknown step
- **WHEN** a request asks to start a step that the app doesn't have, and names no folder
- **THEN** the answer is 404, because the name of the step is checked first

#### Scenario: Command line
- **WHEN** `python -m curator run` gets a folder that doesn't exist
- **THEN** it stops with the same words and exit code 2, as before

### Requirement: A window sends only what was changed in it
A request of the page that only asks for the selection, such as the one that opening Rank or Finish makes, SHALL contain only the settings that the user changed in that window since the page last took the app's settings. The answer SHALL have the app's settings, and the page SHALL show and use them. A start of a step, God Mode and an export SHALL go on sending every setting that the window shows.

#### Scenario: A tab is opened in a window with older settings
- **WHEN** two windows show a ranked folder with a TOP 50, the user sets TOP N to 6 in the first one, and then opens Finish and Rank again in the second one
- **THEN** the app still holds 6, and the second window shows 6 as TOP N and the 6 photos

#### Scenario: One weight
- **WHEN** another window changed the weight of colour, and the user then moves the slider of sharpness in this window
- **THEN** the app has both changes, and this window shows the other window's weight of colour

#### Scenario: How alike, while People is shown
- **WHEN** another window changed how alike faces must be, and a window that shows the people learns of it with the answer to a request
- **THEN** the slider shows the other value, and the people are those for that value

#### Scenario: Changed while the answer is on its way
- **WHEN** the user changes TOP N, and changes it again before the answer to the first change is there
- **THEN** the control keeps the second value, and the app gets it

#### Scenario: Start with older settings
- **WHEN** another window changed TOP N, and the user presses Start in a window that still shows the older value
- **THEN** the step starts with everything that this window shows, and the app holds that

#### Scenario: Command line
- **WHEN** `python -m curator run` processes a folder
- **THEN** none of this applies, because the command takes its settings only from its options
