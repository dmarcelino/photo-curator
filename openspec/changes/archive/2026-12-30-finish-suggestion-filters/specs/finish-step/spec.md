# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: The same photos in Rank and Finish
Rank and Finish SHALL show the same TOP N, in the same order, except for the photos that a filter in Finish leaves out. Changing between the steps SHALL keep it, and SHALL NOT measure or decode any photo for the selection.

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
The user SHALL be able to remove a photo from the selection, and to restore removed photos, in Rank and in Finish. In Rank, the next photo SHALL take the place of a removed one. In Finish, nothing SHALL take its place. Except for the photos that a filter in Finish leaves out, both steps SHALL show the same photos, and how many were removed in Finish.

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
