# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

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
