# finish-step Specification

## Purpose

Gives everything that happens to the selected photos, improving and exporting them, a step of its own, so that choosing photos and finishing them don't get in each other's way.

## Requirements

### Requirement: Finish as the fourth step
The page SHALL have the step Finish after Rank. Finish SHALL have the improvements and the export. Rank SHALL have only what decides which photos are selected, and the details of their scores.

#### Scenario: Rank
- **WHEN** the user opens Rank for a ranked folder
- **THEN** it has the weights, TOP N and People Coverage, and no controls for crops or for the export

#### Scenario: Finish
- **WHEN** the user opens Finish for a ranked folder
- **THEN** it has the improvements and the export controls, and shows photos with an accepted crop as cropped

#### Scenario: Small window
- **WHEN** the window is 900 pixels high
- **THEN** the button that exports is visible in Finish without scrolling

### Requirement: The same photos in Rank and Finish
Rank and Finish SHALL show the same TOP N, except for the photos that a filter in Finish leaves out, and in the same order, unless the user chose the order by date in Finish. Changing between the steps SHALL keep it, and SHALL NOT measure or decode any photo for the selection. Both SHALL mark the photos that the user included.

#### Scenario: Going back and forth
- **WHEN** the user goes from Rank to Finish and back
- **THEN** both show the same photos without another start

#### Scenario: Other weights
- **WHEN** the user goes back from Finish to Rank, changes a weight or TOP N, and opens Finish again
- **THEN** Finish shows the new TOP N at once

#### Scenario: Looking at another step
- **WHEN** the user opens Cull, Dedup or People after ranking, starts nothing there, and goes back to Rank or Finish
- **THEN** the TOP N is still there

#### Scenario: Included photo
- **WHEN** the user includes a photo of the TOP N in Rank and opens Finish
- **THEN** both steps show it with the mark for included photos

### Requirement: Removing photos in both steps
The user SHALL be able to remove a photo from the selection, and to restore removed photos, in Rank and in Finish. In Rank, the next photo SHALL take the place of a removed one. In Finish, nothing SHALL take its place until Rank runs again or the app restarts. A removed photo SHALL stay removed until the user restores it or includes it, also when Rank runs again and after a restart. Except for the photos that a filter in Finish leaves out, both steps SHALL show the same photos, how many were removed, and how many of those in Finish. The large view of a photo SHALL only offer what is about that photo: it SHALL NOT offer to restore all removed photos.

#### Scenario: Removed in Rank
- **WHEN** the user removes one of the TOP 50 in Rank, and more photos were ranked
- **THEN** both steps show 50 photos, with the next one among them

#### Scenario: Removed in Finish
- **WHEN** the user removes one of the TOP 50 in Finish
- **THEN** both steps show the other 49, an export has those 49, and Rank says that one was removed in Finish

#### Scenario: Another TOP N or other weights
- **WHEN** the user removed a photo in Finish, and then changes TOP N or a weight
- **THEN** the photo stays removed, and nothing takes its place if it would be in the new selection

#### Scenario: Ranking again
- **WHEN** the user removed one photo in Rank and one in Finish, and presses Start in Rank
- **THEN** both photos are still removed, the selection is full again without them, and no photo counts as removed in Finish any more

#### Scenario: After a restart
- **WHEN** the user removed a photo, restarts the app and ranks the folder again
- **THEN** the photo is not in the TOP N, and Rank says that one photo is removed

#### Scenario: Restoring
- **WHEN** the user removed photos and presses "restore all"
- **THEN** no photo of the folder counts as removed any more, and the selection is made as if none had been removed

#### Scenario: In the large view
- **WHEN** the user removed photos and opens the large view of a photo in Rank or Finish
- **THEN** it offers to include and to remove this photo, and nothing that changes another photo

#### Scenario: Someone is no longer covered
- **WHEN** People Coverage is on, and the user removes in Finish the only photo of a person
- **THEN** no other photo is chosen for them, and both steps say that this person is not covered

### Requirement: Finish needs a ranking
Finish SHALL only show, improve and export photos of a folder that was ranked. Without a ranking of the chosen folder, it SHALL say that Rank comes first, and SHALL start nothing.

#### Scenario: Not ranked yet
- **WHEN** the user opens Finish before ranking the chosen folder
- **THEN** it says that the folder has to be ranked first, and there is nothing to export

#### Scenario: Another folder
- **WHEN** the user ranked one folder, and then chooses another one and opens Finish
- **THEN** the photos of the first folder are not shown as if they belonged to the second one

#### Scenario: Cull or Dedup ran again
- **WHEN** the user runs Cull or Dedup again after ranking
- **THEN** Rank and Finish ask to run Rank again

### Requirement: Ranking from before a change in Cull
If the user changes in Cull whether a photo of the ranked folder is kept, Rank and Finish SHALL say that the TOP N can be from before that change, until Rank runs again.

#### Scenario: Marked blurry after ranking
- **WHEN** the user marks a photo of the TOP N blurry in Cull and opens Finish
- **THEN** Finish shows the TOP N with a note that Cull was changed since, and that running Rank again updates it

#### Scenario: Ranked again
- **WHEN** the user then runs Rank again
- **THEN** the photo is no longer in the TOP N, and the note is gone

### Requirement: Ranking of only a part of the photos
If Rank ended before it scored all photos that can be selected, Rank and Finish SHALL say how many were scored, and that better ones can be missing.

#### Scenario: Rank was stopped early
- **WHEN** the user stops Rank after 100 of 3000 photos, opens Cull, and then opens Finish
- **THEN** Finish shows the TOP N of those 100 photos, and says that only 100 of 3000 were scored

#### Scenario: Stopped after the TOP N was final
- **WHEN** the user stops Rank while it scores the photos that are left out
- **THEN** there is no such note, because nothing is missing from the TOP N

### Requirement: Looking for improvements
The app SHALL look for improvements only when the user starts this in Finish, or as the last part of God Mode, and only for those that are switched on. It SHALL look only in the photos of the TOP N, as it is when the search starts. The search SHALL NOT change the TOP N. If the TOP N has photos that were not searched for an improvement that is switched on, Finish SHALL say so.

#### Scenario: Ranking with an improvement switched on
- **WHEN** suggestions for crops are switched on, and the user starts Rank
- **THEN** Rank doesn't look for crops, and Finish says that they have not been looked for yet

#### Scenario: Large folder
- **WHEN** the TOP N has 50 of 400 photos, and the user starts the search
- **THEN** the app looks in these 50 photos, and doesn't open any other photo for it

#### Scenario: Other selection just before the search
- **WHEN** the app still has other weights or another N than the page, and the user starts the search or God Mode on the page
- **THEN** the app looks in the photos that the page shows as the TOP N

#### Scenario: Other selection after the search
- **WHEN** the search is complete, and the user then changes a weight, TOP N or the removed photos so that other photos are in the TOP N
- **THEN** the suggestions found so far stay, Finish says that not all photos of the TOP N were searched, and the next search only measures those that are new

#### Scenario: Fewer photos after the search
- **WHEN** the search is complete, and the user then chooses a smaller N or removes a photo in Finish
- **THEN** nothing has to be searched

#### Scenario: Stopped search
- **WHEN** the user stops the search
- **THEN** the TOP N is unchanged and can be exported, the suggestions found so far are shown, and the next search continues with the other photos

#### Scenario: Nothing is switched on
- **WHEN** no improvement is switched on
- **THEN** Finish offers no search, and the photos can be exported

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

### Requirement: Remaining time of the search
While it looks for improvements, the app SHALL say about how long this still takes. It SHALL estimate that from how many photos still have to be measured, including those that need another look for a kind of improvement, and from how long the last of them took. Photos with saved results SHALL NOT count for either. Before enough photos were measured to estimate it, the app SHALL give no remaining time.

#### Scenario: Faces are known already
- **WHEN** the faces in all photos of the TOP N were found before, and the app now measures how light they are
- **THEN** the remaining time follows from how long these measurements take, and not from the photos that took no time

#### Scenario: Most photos need another look
- **WHEN** 40 of 50 photos have faces that are large enough to compare
- **THEN** the remaining time counts all 40

#### Scenario: Only some photos are new
- **WHEN** 50 of 60 photos in the TOP N were searched before
- **THEN** the remaining time counts only what the other 10 need

### Requirement: Filters for suggestions
Finish SHALL have the filters "Crop suggested" and "Dark faces" above the photos of the TOP N. The user SHALL be able to switch each one on and off on its own. With one filter on, Finish SHALL show only the photos that have the label with its name. With both on, it SHALL show the photos that have at least one of the two labels. With none on, it SHALL show the whole TOP N.

#### Scenario: One filter
- **WHEN** 8 photos of the TOP 50 have the label "Crop suggested", and the user switches this filter on
- **THEN** Finish shows these 8 photos, in the order of the TOP N and with their ranks in it

#### Scenario: Both filters
- **WHEN** 8 photos have only the label "Crop suggested", 5 have only "Dark faces" and 2 have both, and the user switches both filters on
- **THEN** Finish shows these 15 photos, each of them once

#### Scenario: Switched off again
- **WHEN** the user switches off the last filter that is on
- **THEN** Finish shows the whole TOP N again

#### Scenario: Decided
- **WHEN** the filter "Crop suggested" is on, and the user accepts the crop of a photo that has no other suggestion
- **THEN** the photo is no longer in the filtered gallery, and is there as cropped when the filter is off

#### Scenario: No photo has the label
- **WHEN** a filter is on and no photo of the TOP N has its label, or none has it any more
- **THEN** Finish says so and how to see all photos again, and the filter can be switched off

#### Scenario: Not ranked yet
- **WHEN** Finish has no TOP N of the chosen folder
- **THEN** there are no filters

### Requirement: Filters only change what is shown
The filters SHALL NOT change the TOP N, the numbers of suggestions that Finish gives for it, or what is exported. While a filter is on, Finish SHALL say how many photos of the TOP N are shown.

#### Scenario: Export
- **WHEN** a filter shows 12 photos of the TOP 50, and the user exports
- **THEN** the button says 50 photos, and the export has all 50

#### Scenario: Numbers
- **WHEN** a filter shows 12 photos of the TOP 50
- **THEN** Finish says that 12 of 50 are shown, and the numbers of suggestions are still those of all 50 photos

#### Scenario: Rank
- **WHEN** a filter is on in Finish, and the user opens Rank
- **THEN** Rank shows the whole TOP N

### Requirement: Filters in the large view and the review
The large view and the review of suggestions SHALL go only through the photos that the filters show. A photo that loses its label while the large view is open SHALL stay in it until the user closes it. If only one filter is on, each photo SHALL open with the improvement of that filter.

#### Scenario: Going to the next photo
- **WHEN** a filter is on, and the user opens a photo and goes to the next one
- **THEN** it is the next one of the photos that the filter shows

#### Scenario: Review
- **WHEN** only the filter "Dark faces" is on, and the user starts to review the suggestions
- **THEN** the review has only photos with this label, and begins each one with its brightness, also if it has a suggestion for a crop

#### Scenario: Accepting in the large view
- **WHEN** the filter "Crop suggested" is on, and the user accepts a crop in the large view
- **THEN** the large view still shows this photo, with the crop in use, and the user can undo it there

### Requirement: How long filters stay on
The filters SHALL stay as they are when the user opens another step, changes the selection or looks for improvements. They SHALL be off after Cull, Dedup or Rank was started.

#### Scenario: Going back and forth
- **WHEN** a filter is on, and the user goes to Rank and back to Finish
- **THEN** the filter is still on, and Finish shows the photos of the current TOP N that have its label

#### Scenario: During the search
- **WHEN** a filter is on while the app looks for improvements
- **THEN** photos appear in the filtered gallery when a suggestion was found for them

#### Scenario: God Mode
- **WHEN** a filter was on, and the user then runs God Mode
- **THEN** it ends in Finish with the whole TOP N, and no filter is on

### Requirement: Ranking without the last Dedup
If Rank left the last Dedup of the folder aside and ranked any photo, Rank and Finish SHALL say why, that the TOP N can have duplicates, and to run Dedup and then Rank again, until Rank runs again. They SHALL say so wherever they show that TOP N, like the note about a change in Cull: also in Finish after God Mode, and on a page that was loaded again. Without an earlier Dedup of the folder that kept something, there SHALL be no such note.

#### Scenario: A setting that changes during God Mode
- **WHEN** God Mode runs Dedup, and the user changes the RAW+JPG setting before Rank is started
- **THEN** God Mode goes on and ends in Finish, which shows a note that the RAW+JPG setting changed since Dedup, so the TOP N can have duplicates, and to run Dedup and then Rank again

#### Scenario: Loaded again
- **WHEN** Rank left a Dedup aside because of the file type, and the user reloads the page
- **THEN** Rank shows the TOP N with that note, and so does Finish

#### Scenario: Cull changed before Rank
- **WHEN** the user marked a kept photo blurry in Cull after Dedup, and then ran Rank
- **THEN** Rank and Finish show the same kind of note, with the change in Cull as the reason

#### Scenario: Dedup and Rank again
- **WHEN** the user then runs Dedup and Rank with the same settings
- **THEN** the note is gone

#### Scenario: Never deduped
- **WHEN** the user runs Cull and Rank for a folder without Dedup
- **THEN** there is no such note, as before

### Requirement: The order of the photos in Finish
The user SHALL be able to choose whether Finish shows the TOP N by rank, best first, or by date, oldest first, with the photos without a date after the others. Exactly one of the two SHALL be selected, and by rank SHALL be the one that is used first. The browser SHALL remember the choice, also after a reload of the page and a restart of the app.

#### Scenario: By date
- **WHEN** the user chooses the order by date in Finish
- **THEN** the photos are in the order in which they were taken, and the order by rank is no longer selected

#### Scenario: The large view follows
- **WHEN** the order is by date, and the user goes to the next photo in the large view
- **THEN** it shows the photo that was taken next

#### Scenario: Photo without a date
- **WHEN** the order is by date, and one photo of the TOP N has no date
- **THEN** it comes after all the others

#### Scenario: Photos taken at the same time
- **WHEN** two photos were taken in the same second
- **THEN** the better ranked one comes first

#### Scenario: Remembered choice
- **WHEN** the user chose the order by date, and reloads the page in the same browser
- **THEN** Finish shows the photos by date again

### Requirement: The order only changes what Finish shows
The order that the user chose in Finish SHALL NOT change the selection: each photo SHALL keep its rank and show it, Rank SHALL stay in the order of the ranks, and an export SHALL be the same with either order.

#### Scenario: Ranks stay
- **WHEN** the order in Finish is by date
- **THEN** each photo shows the rank that it has in Rank

#### Scenario: Back in Rank
- **WHEN** the order in Finish is by date, and the user opens Rank
- **THEN** Rank shows the photos by rank

#### Scenario: Export
- **WHEN** the order is by date, and the user exports
- **THEN** the files are the same, with the same names, as with the order by rank
