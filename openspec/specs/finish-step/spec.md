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
Rank and Finish SHALL show the same TOP N, in the same order. Changing between the steps SHALL keep it, and SHALL NOT measure or decode any photo for the selection.

#### Scenario: Going back and forth
- **WHEN** the user goes from Rank to Finish and back
- **THEN** both show the same photos without another start

#### Scenario: Other weights
- **WHEN** the user goes back from Finish to Rank, changes a weight or TOP N, and opens Finish again
- **THEN** Finish shows the new TOP N at once

#### Scenario: Looking at another step
- **WHEN** the user opens Cull, Dedup or People after ranking, starts nothing there, and goes back to Rank or Finish
- **THEN** the TOP N is still there

### Requirement: Removing photos in both steps
The user SHALL be able to remove a photo from the selection, and to restore removed photos, in Rank and in Finish. In Rank, the next photo SHALL take the place of a removed one. In Finish, nothing SHALL take its place. Both steps SHALL show the same photos, and how many were removed in Finish.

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
- **WHEN** the user removed photos and presses Start in Rank
- **THEN** no photo counts as removed any more, and the selection is full again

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
The app SHALL look for improvements only when the user starts this in Finish, or as the last part of God Mode, and only for those that are switched on. It SHALL look in all photos of the ranked folder that are suitable, whether or not they are selected. The search SHALL NOT change the TOP N.

#### Scenario: Ranking with an improvement switched on
- **WHEN** suggestions for crops are switched on, and the user starts Rank
- **THEN** Rank doesn't look for crops, and Finish says that they have not been looked for yet

#### Scenario: Other selection after the search
- **WHEN** the search is complete, and the user then changes a weight, TOP N or the removed photos
- **THEN** photos that are new in the TOP N have their suggestions without another search

#### Scenario: Stopped search
- **WHEN** the user stops the search
- **THEN** the TOP N is unchanged and can be exported, the suggestions found so far are shown, and the next search continues with the other photos

#### Scenario: Nothing is switched on
- **WHEN** no improvement is switched on
- **THEN** Finish offers no search, and the photos can be exported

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
- **THEN** God Mode starts nothing, and Finish names the command that installs it

#### Scenario: Stopped in Finish
- **WHEN** the user stops God Mode while it looks for improvements
- **THEN** the TOP N is complete and can be exported

#### Scenario: Nothing to rank
- **WHEN** Rank finds no photo that can be selected
- **THEN** God Mode ends in Rank, which says so
