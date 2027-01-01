# Spec Delta

## MODIFIED Requirements

### Requirement: How a step ended
The progress of Cull, Dedup, Rank, Finish and People SHALL say in a field `outcome` how the step ended: `finished` when it ran to its end, `stopped` when it ended because of a request to stop, and `failed` when anything else ended it. Before the step has run and while it runs, the field SHALL be `null`. The status of a step that failed SHALL begin with "Error", whatever ended it. The other texts of the status SHALL stay as they are.

#### Scenario: Finished
- **WHEN** a step runs to its end
- **THEN** its progress has `outcome` `finished`, and is no longer running

#### Scenario: Stopped
- **WHEN** the user stops a step while it processes photos
- **THEN** its progress has `outcome` `stopped`, and its status begins with "Stopped"

#### Scenario: Failed
- **WHEN** an error ends a step, for example because a measurement can't be saved
- **THEN** its progress has `outcome` `failed`, is no longer running, and its status begins with "Error" and has the reason

#### Scenario: Ended by something that is no usual error
- **WHEN** a step is ended by something that programs don't normally catch, such as a request to leave the program
- **THEN** its progress has `outcome` `failed`, is no longer running, and its status begins with "Error" and names the kind of what ended it, and then its text if it has one, in place of the last progress text: "Error: KeyboardInterrupt", or "Error: SystemExit: 1"
- **AND** the next start of a step is not refused

#### Scenario: Running
- **WHEN** a step that failed before is started again
- **THEN** its `outcome` is `null` until it ends

#### Scenario: Stop that came too late
- **WHEN** the user presses Stop after the step has processed its last photo
- **THEN** the step ends with `outcome` `finished`

#### Scenario: Command line
- **WHEN** a command of the command line ends
- **THEN** it reports how it ended with its exit code and messages as before, and has no `outcome`

## ADDED Requirements

### Requirement: One folder under another spelling is the same folder
Where the app asks whether a request is about the folder of earlier results, it SHALL compare the folders and not their names: a name with a separator at its end, a link to the folder, and another case of the name where the system ignores case are the same folder. A result SHALL be of the folder that its name meant when its step started: if a link points to another folder later, that is another folder. What the app answers about a folder SHALL keep the spelling of the request that it came with.

#### Scenario: A separator at the end
- **WHEN** Cull ran for `…/photos` and left out a blurry photo, and Rank is started for `…/photos/`
- **THEN** Rank uses that Cull, and the blurry photo is not ranked

#### Scenario: A link
- **WHEN** Cull ran for a folder, and Rank is started for a link to that folder
- **THEN** Rank uses that Cull

#### Scenario: A link that points to another folder later
- **WHEN** Cull ran for a link to one folder, the link then points to another one, and Rank is started for the link, or for the other folder under its own name
- **THEN** Rank doesn't use that Cull, also for photos with the same names
- **AND** a Rank for the first folder under its own name uses it

#### Scenario: Cull for a link that points to another folder later
- **WHEN** a link was ranked, it then points to another folder, and Cull is started for the link
- **THEN** the ranked folder is `null`, because the page would show that ranking under the same name

#### Scenario: Another case
- **WHEN** the system ignores case in names, Cull ran for `…/photos`, and Rank is started for `…/PHOTOS`
- **THEN** Rank uses that Cull

#### Scenario: A system that keeps case apart
- **WHEN** the system takes `photos` and `PHOTOS` for two folders, and both exist
- **THEN** a result for one is not used for the other

#### Scenario: Cull under another spelling replaces the ranking
- **WHEN** `…/photos` was ranked, and Cull or Dedup is started for `…/photos/`
- **THEN** the ranked folder is `null` until Rank has made a new ranking, as for the same spelling

#### Scenario: A mark
- **WHEN** Cull ran for `…/photos`, Dedup and Rank for `…/photos/`, and the user then changes in Cull whether a photo is kept
- **THEN** the next Rank doesn't build on that Dedup, and the ranking says that Cull was changed since, as for the same spelling

#### Scenario: The answers keep the spelling
- **WHEN** Rank is started for `…/photos/`
- **THEN** the app names `…/photos/` as the folder of the running step and then as the ranked folder, letter for letter

#### Scenario: Another folder
- **WHEN** Cull ran for one folder, and Rank is started for a folder with other contents
- **THEN** Rank doesn't use that Cull, as before

#### Scenario: Command line
- **WHEN** `python -m curator run` gets a folder in any of these spellings
- **THEN** it processes it as before: it does every step in one run, and builds on no earlier result

### Requirement: Asking for the ranges looks no folder up
A request that only asks for the ranges of dates SHALL NOT make the app look the folder up on the disk, because another page in the browser can send it with any name, and looking up a name can make the system contact another computer. The app SHALL only compare the text of the name with the names that a step was started for. A separator at the end makes no difference.

#### Scenario: A name that no step was started for
- **WHEN** the page asks which ranges the steps have for a name on another computer, such as `//other.invalid/share`
- **THEN** the app looks nothing up, and answers that there are none

#### Scenario: A link that no step was started for
- **WHEN** Cull ran for a folder, and the page asks for the ranges for a link to it
- **THEN** the app answers that there are none, and the page shows the selected dates
- **AND** a start of Dedup for that link still uses that Cull and its dates, and from then on, the app answers with the ranges for the link

#### Scenario: A separator at the end
- **WHEN** Dedup ran for `…/photos`, and the page asks for the ranges for `…/photos/`
- **THEN** the answer is the same as for `…/photos`
