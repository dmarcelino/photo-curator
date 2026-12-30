# crop-suggestions Specification

## Purpose

Suggests closer crops for photos in which the people are far away, so that the user can improve the composition of exported photos without losing anyone and without changing an original.

## Requirements

### Requirement: Optional crop suggestions
The app SHALL suggest crops only if the user switches this on in Finish or in `run`. It SHALL be off by default. Suggestions SHALL need no installation. They SHALL NOT change any tier, group, score or the selection.

#### Scenario: Switched off
- **WHEN** the user ranks a folder and opens Finish without switching suggestions on
- **THEN** no photo has a suggestion, and nothing is measured for suggestions

#### Scenario: Same selection
- **WHEN** the same folder is ranked and finished with and without suggestions, and the other settings are the same
- **THEN** the TOP N is the same

#### Scenario: Without people recognition
- **WHEN** people recognition is not installed and the user switches suggestions on
- **THEN** the suggestions are the same as with people recognition

#### Scenario: Model is not installed
- **WHEN** the user switches suggestions on and an included model file is missing or damaged
- **THEN** the page says so and how to repair it, and everything else works

### Requirement: Only photos with distant people
The app SHALL suggest a crop only for a photo in which every recognised face is small in the frame and the main people take up less than half of its width. The main people are those whose faces are at least half as tall as the largest face.

#### Scenario: Two people far away
- **WHEN** a photo shows two people whose faces are 6% of its height, close to each other
- **THEN** the photo can get a suggestion

#### Scenario: Portrait
- **WHEN** the largest face is 20% of the height of the photo
- **THEN** there is no suggestion

#### Scenario: Landscape
- **WHEN** no face was found in a photo
- **THEN** there is no suggestion

#### Scenario: Wide group
- **WHEN** the main people are spread over more than half of the width
- **THEN** there is no suggestion

### Requirement: Cautious crops
A suggestion in the shape of the photo SHALL be between 1.2 and 1.4 times closer, and as close as the other requirements allow. The longest side of a suggestion SHALL have at least 2048 pixels of the original.

#### Scenario: Enough room
- **WHEN** everyone fits in a crop that is 1.4 times closer
- **THEN** the suggestion is 1.4 times closer and has the same shape as the photo

#### Scenario: Less room
- **WHEN** everyone fits in a crop that is 1.25 times closer, but not in a closer one
- **THEN** the suggestion is 1.25 times closer

#### Scenario: Small photo
- **WHEN** a crop would leave fewer than 2048 pixels on its longest side
- **THEN** it is not suggested

### Requirement: Nobody is cut off
A suggestion SHALL contain every recognised face that is large enough to compare, and the whole visible body of each main person, with space around them. Its edges SHALL NOT cut through any other person who was found.

#### Scenario: Person at the side
- **WHEN** every possible crop would cut through another person
- **THEN** there is no suggestion

#### Scenario: Body is not found
- **WHEN** the face of a main person was found, but not their body
- **THEN** there is no suggestion

#### Scenario: Body already cut off in the photo
- **WHEN** the legs of a main person end at the lower edge of the photo
- **THEN** a suggestion keeps that edge, so that no more of the person is cut off

#### Scenario: People Coverage
- **WHEN** a photo was selected so that someone appears, and the user accepts a suggestion for it
- **THEN** that person is still in the photo

### Requirement: Vertical suggestion
A horizontal photo with distant people SHALL also get a vertical suggestion, with the sides of its shape exchanged, if the main people fit in it. It SHALL be at most 1.2 times closer. A photo can have only one of the two suggestions.

#### Scenario: Both shapes
- **WHEN** the main people of a horizontal photo fit in both shapes
- **THEN** the user can choose between the two suggestions and the whole photo

#### Scenario: Only vertical
- **WHEN** a horizontal crop would cut someone off, and a vertical one wouldn't
- **THEN** only the vertical one is suggested

#### Scenario: Vertical photo
- **WHEN** the photo is already vertical or square
- **THEN** it gets no suggestion in another shape

### Requirement: People next to the main people
A vertical suggestion SHALL include the people right next to the main people, also if their faces were not found, and be centred on all of them with space at both sides. If they don't fit without being cut, it SHALL be centred on the main people and leave the others out completely.

#### Scenario: Someone who looks away
- **WHEN** a person of similar height stands right next to the main person with their back to the camera, and both fit
- **THEN** the vertical suggestion is centred on both

#### Scenario: Not enough room
- **WHEN** the main people and the person next to them don't fit in a vertical crop together
- **THEN** the suggestion shows the main people, and no part of the other person is cut through

#### Scenario: Crowd
- **WHEN** other people stand in a row that begins next to the main person
- **THEN** only those right next to the main person count as next to them

### Requirement: Comparing and accepting
In Finish, the page SHALL mark the photos of the TOP N that have a suggestion, say how many there are, and show the whole photo next to its suggestions. A crop SHALL only be used after the user accepts it, and the user SHALL be able to undo it with one action.

#### Scenario: Comparing
- **WHEN** the user opens a photo that has two suggestions in Finish
- **THEN** the whole photo and both crops are shown next to each other, and none of the crops is accepted

#### Scenario: Going through the suggestions
- **WHEN** the user starts to review the suggestions
- **THEN** they can go from one photo with a suggestion to the next without the photos in between

#### Scenario: Accepting
- **WHEN** the user accepts a suggestion
- **THEN** Finish shows the photo as cropped, with a label that says so

#### Scenario: Undo
- **WHEN** the user undoes a crop
- **THEN** the whole photo is shown and exported again

#### Scenario: Not saved
- **WHEN** an accepted crop can't be saved
- **THEN** the page says why and doesn't show the photo as cropped

### Requirement: Accepted crops are remembered
The app SHALL save each accepted crop for the photo in its folder, and use it after a restart, also if suggestions are switched off or the models were removed. It SHALL NOT change an accepted crop by itself.

#### Scenario: Restart
- **WHEN** the user accepts a crop, restarts the app, ranks the folder and opens Finish without switching suggestions on
- **THEN** the photo is still shown as cropped, and the crop can be undone

#### Scenario: Renamed photo
- **WHEN** a photo with an accepted crop gets another name in the same folder
- **THEN** the crop still applies

#### Scenario: Edited photo
- **WHEN** a photo with an accepted crop is edited or replaced by another one
- **THEN** the crop no longer applies

#### Scenario: Copy
- **WHEN** a photo with an accepted crop is copied, in the same folder or to another one
- **THEN** the copy is not cropped

### Requirement: Measured only where needed, and reused
The app SHALL look for bodies only in photos with distant people, save the result at once, and reuse it under the same rules as other measurements. A photo in which this fails SHALL get no suggestion and SHALL NOT stop the run.

#### Scenario: Second run
- **WHEN** suggestions are made again for an unchanged folder after a restart
- **THEN** no photo is decoded for them, and the suggestions are the same

#### Scenario: Stopped run
- **WHEN** the user stops the search in Finish, or `run`, while it looks for bodies, and starts it again
- **THEN** it continues with the photos that are not done yet

#### Scenario: Unreadable photo
- **WHEN** one of the photos can't be read any more
- **THEN** it has no suggestion, and the others get theirs

### Requirement: Suggestions don't describe faces
Looking for crops SHALL save where faces are in a photo, but not the description that is used to recognise a person. It SHALL use the faces that People or People Coverage already found, instead of looking for them again.

#### Scenario: Only suggestions are used
- **WHEN** the user looks for crops in a folder and never uses People or People Coverage
- **THEN** the saved data has no description of any face

#### Scenario: After People
- **WHEN** People has finished for a folder and the user then looks for crops
- **THEN** no photo is searched for faces again

#### Scenario: Second search
- **WHEN** the user looks for crops again in an unchanged folder after a restart
- **THEN** no photo is decoded for finding faces or bodies, and the suggestions are the same
