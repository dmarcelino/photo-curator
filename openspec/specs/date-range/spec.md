# date-range Specification

## Purpose
Lets the user restrict a photo folder to a period of time, so that sessions that were taken at other times are neither processed nor selected.

## Requirements

### Requirement: Choosing a period in Cull
Cull SHALL offer a slider with two handles, for the start and the end of the period, once the app knows when the photos in the chosen folder were taken. This SHALL NOT need a run of any step. At first, the full range SHALL be selected.

#### Scenario: Folder with several sessions
- **WHEN** the user chooses a folder with photos of three sessions
- **THEN** Cull shows the slider with the full range selected, and no photo was measured for it

#### Scenario: Range not changed
- **WHEN** the user starts Cull without moving a handle
- **THEN** all photos in the folder are processed, also those without a date

#### Scenario: Applies with Start
- **WHEN** the user moves a handle after Cull has finished
- **THEN** the shown photos stay as they are until the user starts Cull again

#### Scenario: Keyboard
- **WHEN** the user reaches a handle with the keyboard and presses an arrow key
- **THEN** the handle moves by one session, and a screen reader says the new date and time

#### Scenario: Handles meet
- **WHEN** the user moves the start handle to the session of the end handle
- **THEN** only that session is in the range, and the start can't be moved past the end

### Requirement: Sessions
The slider SHALL have one stop for each session. A new session SHALL start where more than two hours lie between a photo and the next one. The start handle SHALL select a session from its first photo on, and the end handle up to its last photo.

#### Scenario: Lunch and dinner
- **WHEN** a folder has photos from 12:04 to 15:10 and from 19:02 to 22:47 of the same day
- **THEN** the slider has two stops, and the user can select only the lunch or only the dinner

#### Scenario: Past midnight
- **WHEN** a folder has photos of a party from 20:00 to 02:00, without a gap of more than two hours
- **THEN** they are one session

#### Scenario: Only one session
- **WHEN** all photos with a date belong to one session
- **THEN** there is no slider, and the user can still narrow the range with the exact times

### Requirement: Exact times
Cull SHALL show the start and the end of the range as dates with times, and the user SHALL be able to enter others. Both SHALL be part of the range, to the minute. If the start is after the end, the page SHALL say so, and SHALL start no step with this range.

#### Scenario: Sessions close together
- **WHEN** a lunch ends at 17:30 and a dinner starts at 18:30, and the user enters 18:00 as the start
- **THEN** the photos of the lunch are outside the range

#### Scenario: Last minute
- **WHEN** the end is 22:47, and a photo was taken at 22:47:58
- **THEN** the photo is in the range

#### Scenario: Start after the end
- **WHEN** the user enters a start that is after the end, and presses Start or God Mode
- **THEN** the page says what is wrong, and nothing is started

#### Scenario: Unfinished time
- **WHEN** the user has cleared a part of a time, such as the hour, and presses Start
- **THEN** nothing starts, Cull says that the time is not complete, and the last complete one stays selected

### Requirement: When a photo was taken
The app SHALL use the time that the camera recorded for the photo, as it is, without converting between time zones. It SHALL NOT use the date of the file or the date of the last edit instead.

#### Scenario: Copied photo
- **WHEN** a photo from June is copied to the folder in October
- **THEN** it belongs to June

#### Scenario: RAW and HEIC
- **WHEN** a folder has JPEG, HEIC and RAW photos of the same session
- **THEN** all of them belong to that session

#### Scenario: Meaningless date
- **WHEN** a camera without a set clock recorded a date such as 0000:00:00
- **THEN** the photo counts as one without a date

### Requirement: Photos without a date
Photos without a recorded time SHALL belong to the full range, and to no narrower one. Cull SHALL say how many there are.

#### Scenario: Narrowed
- **WHEN** a folder has nine photos without a date, and the user moves a handle
- **THEN** these nine are not in the range, and the page says so

#### Scenario: Full range again
- **WHEN** the user moves the handles back to both ends
- **THEN** the photos without a date belong to the range again

#### Scenario: No dates at all
- **WHEN** no photo in the folder has a date
- **THEN** Cull says so instead of showing the slider, and all steps work on the whole folder

### Requirement: Number of photos in the range
Cull SHALL say how many photos of the folder are in the selected range, and SHALL update this when the range changes. If there are none, the page SHALL say so when the user starts a step, and SHALL measure nothing.

#### Scenario: Narrowed
- **WHEN** the user selects a session with 412 photos in a folder with 1630
- **THEN** Cull says that 412 of 1630 photos are in the range

#### Scenario: Nothing in the range
- **WHEN** the user enters times between two sessions and starts Cull
- **THEN** the page says that no photo is in the range, and nothing is measured

### Requirement: Photos outside the range are skipped
A step with a range SHALL give the same result as in a folder that has only the photos in the range. It SHALL NOT measure the others, and SHALL keep what is saved about them.

#### Scenario: Same result
- **WHEN** a folder with two sessions is culled, deduped and ranked with the range of the second one
- **THEN** the tiers, groups, scores and the TOP N are the same as for a folder with only the photos of the second session

#### Scenario: Wider range later
- **WHEN** the user has culled one session, selects two and runs Cull again
- **THEN** only the photos of the added session are measured

#### Scenario: Marks outside the range
- **WHEN** the user marked a photo by hand, runs Cull with a range without it, and then with the full range
- **THEN** the photo still has the tier that the user set

### Requirement: One range for all steps
Dedup, Rank and People SHALL use the range of the last complete Cull of the folder. Without one, Rank SHALL use the range of the Dedup that it builds on, and otherwise each step SHALL use the selected range. Rank builds on a Dedup only if that Dedup still fits, which includes that it was made with the same file type and RAW+JPG setting. These steps SHALL show which range they use.

#### Scenario: God Mode
- **WHEN** the user selects a range and starts God Mode
- **THEN** all steps use it, and Finish shows and exports only photos in the range

#### Scenario: Without Cull
- **WHEN** the user selects a range and starts Rank for a folder that was never culled
- **THEN** only the photos in the range are ranked

#### Scenario: Stopped Cull
- **WHEN** the user stops Cull, selects another range and starts Dedup
- **THEN** Dedup uses the range that is selected now

#### Scenario: A Dedup that Rank doesn't build on
- **WHEN** a folder was never culled, Dedup ran with the range of one session, and the user selects another session and starts Rank with another file type
- **THEN** Rank uses the range that is selected now, because it doesn't build on that Dedup
- **AND** with the file type that Dedup had, Rank uses the range of that Dedup, as before

### Requirement: Range changed after a step
If the selected range is no longer the one that a step used or would use, Dedup, Rank, Finish and People SHALL say so and name the step to run again. They SHALL go on working with the range they have.

#### Scenario: Moved after Cull
- **WHEN** the user runs Cull with one session, selects another one and opens Dedup
- **THEN** Dedup says that the dates were changed and that Cull has to run again, and starting Dedup uses the range of that Cull

#### Scenario: Moved back
- **WHEN** the user moves the handles back to where they were
- **THEN** the message is gone

### Requirement: Range belongs to the folder
The selected range SHALL apply only to the folder for which it was chosen. Choosing another folder SHALL select its full range.

#### Scenario: Another folder
- **WHEN** the user narrows the range and then chooses another folder
- **THEN** the slider shows the dates of the new folder with the full range selected

#### Scenario: Slow folder
- **WHEN** the user chooses another folder while the app still reads the dates of the first one
- **THEN** the dates of the first folder are not shown for the second one

### Requirement: Reading the dates
While the app reads the dates, Cull SHALL say how far it is, and the user SHALL be able to start any step with the full range. A photo whose date can't be read SHALL count as one without a date on the slider, and SHALL NOT keep the others from being read. A step with a narrowed range SHALL report a photo that can't be opened as unreadable, and not as one without a date.

#### Scenario: Large folder on a slow card
- **WHEN** the user presses Start while the dates are still being read
- **THEN** the step works on the whole folder

#### Scenario: Damaged photo
- **WHEN** one photo in the folder is damaged
- **THEN** the slider appears with the other photos, and the damaged one counts as one without a date

#### Scenario: Photo that can't be opened
- **WHEN** a photo can't be opened while a step with a narrowed range reads the dates
- **THEN** the step works on the other photos in the range, says that this one could not be read, and tries it again the next time
