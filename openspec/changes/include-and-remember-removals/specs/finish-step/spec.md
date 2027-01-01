# Spec Delta

## MODIFIED Requirements

### Requirement: The same photos in Rank and Finish
Rank and Finish SHALL show the same TOP N, in the same order, except for the photos that a filter in Finish leaves out. Changing between the steps SHALL keep it, and SHALL NOT measure or decode any photo for the selection. Both SHALL mark the photos that the user included.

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
The user SHALL be able to remove a photo from the selection, and to restore removed photos, in Rank and in Finish. In Rank, the next photo SHALL take the place of a removed one. In Finish, nothing SHALL take its place until Rank runs again or the app restarts. A removed photo SHALL stay removed until the user restores it or includes it, also when Rank runs again and after a restart. Except for the photos that a filter in Finish leaves out, both steps SHALL show the same photos, how many were removed, and how many of those in Finish.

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

#### Scenario: Someone is no longer covered
- **WHEN** People Coverage is on, and the user removes in Finish the only photo of a person
- **THEN** no other photo is chosen for them, and both steps say that this person is not covered
