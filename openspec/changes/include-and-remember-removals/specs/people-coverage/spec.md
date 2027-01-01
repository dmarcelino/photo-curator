# Spec Delta

## MODIFIED Requirements

### Requirement: The user's decisions win
People Coverage SHALL NOT choose a photo that the user marked blurry by hand, removed from the selection, or left out with the file type or RAW+JPG setting. If the user removes a photo in Finish, it SHALL NOT choose another one instead. It SHALL keep every photo that the user included and that can be in the standard selection, and SHALL NOT exchange one for another photo. A photo that the user included SHALL count as one that can be chosen also if it is marked blurry by hand.

#### Scenario: Removed photo
- **WHEN** the user removes a photo in Rank that was chosen for someone
- **THEN** the selection is made again without it, and shows the person in another suitable photo if there is one

#### Scenario: Removed in Finish
- **WHEN** the user removes the only selected photo of a person in Finish
- **THEN** the other photos stay the same, and the person is listed as not covered, because the user removed them in Finish

#### Scenario: Marked blurry
- **WHEN** the only photo of a person was marked blurry by hand
- **THEN** it is not in the selection, and the person is listed as not covered

#### Scenario: Included photo that shows someone
- **WHEN** the user included a photo that shows a person well enough
- **THEN** that person counts as covered by it, and no other photo is chosen only for them

#### Scenario: Included photo of a group
- **WHEN** an included photo and a photo that shows more people are similar
- **THEN** the included photo stays in the selection

### Requirement: Filling the other places
The places that are needed neither for the photos that the user included nor for coverage SHALL be filled by score with photos that can be in the standard selection. Among those, photos of people who appear less often than average SHALL be preferred slightly, and photos of people who appear more often SHALL be put back slightly. Photos without people SHALL keep their score.

#### Scenario: Nearly equal scores
- **WHEN** two photos have nearly the same score, and one shows someone who appears seldom and the other someone who appears often
- **THEN** the first one is chosen

#### Scenario: Clearly better photo
- **WHEN** a photo of someone who appears often has a much better score
- **THEN** it is chosen

#### Scenario: Included photos first
- **WHEN** TOP N is 3, one photo is included, and two people each need a photo
- **THEN** the selection has the included photo and one photo for each person, and no place is filled by score

### Requirement: Size, order and repeatability
The selection SHALL never have more than N photos, unless the user included more than N photos that can be selected: then it SHALL have all of those and no others. It SHALL be ordered by score, like the standard selection. The same photos, marks, decisions and settings SHALL always give the same selection.

#### Scenario: Too few places
- **WHEN** N places are not enough to show everyone
- **THEN** the selection has N photos, and the app reports how many people are not covered

#### Scenario: Export
- **WHEN** the user exports the selection
- **THEN** the export has the photos that the page shows, in the same order

#### Scenario: More included photos than places
- **WHEN** TOP N is 2, the user included 3 photos that can be selected, and someone is in none of them
- **THEN** the selection has these 3 photos, and that person is listed as not covered, because no place is left
