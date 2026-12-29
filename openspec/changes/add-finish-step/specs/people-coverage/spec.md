# people-coverage Specification

## MODIFIED Requirements

### Requirement: The user's decisions win
People Coverage SHALL NOT choose a photo that the user marked blurry by hand, removed from the selection, or left out with the file type or RAW+JPG setting. If the user removes a photo in Finish, it SHALL NOT choose another one instead.

#### Scenario: Removed photo
- **WHEN** the user removes a photo in Rank that was chosen for someone
- **THEN** the selection is made again without it, and shows the person in another suitable photo if there is one

#### Scenario: Removed in Finish
- **WHEN** the user removes the only selected photo of a person in Finish
- **THEN** the other photos stay the same, and the person is listed as not covered, because the user removed them in Finish

#### Scenario: Marked blurry
- **WHEN** the only photo of a person was marked blurry by hand
- **THEN** it is not in the selection, and the person is listed as not covered
