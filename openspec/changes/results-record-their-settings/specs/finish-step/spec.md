# Spec Delta

## ADDED Requirements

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
