# Spec Delta

## ADDED Requirements

### Requirement: Private cache folder
When the page starts, the app SHALL make the folder for thumbnails and previews private to the current user, on systems that support this, also if the folder exists already.

#### Scenario: New cache folder on macOS or Linux
- **WHEN** the page starts and the cache folder doesn't exist
- **THEN** it exists afterwards, and only the current user can open it

#### Scenario: Existing folder that others can open
- **WHEN** the page starts and the cache folder exists from an earlier version, open to other users
- **THEN** only the current user can open it afterwards, and the thumbnails in it are still used

#### Scenario: Windows
- **WHEN** the page starts on Windows
- **THEN** the cache folder is in the user's temporary folder as before, and the app doesn't change its permissions

#### Scenario: Command line
- **WHEN** `python -m curator run` processes a folder
- **THEN** it creates no cache folder and writes nothing into one

### Requirement: Another folder when the cache folder can't be private
If the cache folder belongs to another user, is not a real folder, or can't be made private, the app SHALL leave it unchanged and say so in its log. It SHALL use a new private folder in the temporary folder while it runs, and delete that one when it ends. It SHALL NOT delete a folder that it didn't create.

#### Scenario: Folder of another user
- **WHEN** the page starts and another user of the computer owns a folder with the cache folder's name
- **THEN** the app writes nothing into that folder and doesn't change it
- **AND** it says so in its log, and thumbnails and previews work, from a new folder that only the current user can open

#### Scenario: The app ends
- **WHEN** the app uses such a new folder, and the user quits it or closes the window of its launcher
- **THEN** the new folder is deleted with what is in it, and nothing else is
- **AND** that also holds if the app is asked to end a second time, or still answers a request meanwhile

#### Scenario: The new folder can't be deleted
- **WHEN** the app ends and can't delete the new folder
- **THEN** its log says so and names the folder

#### Scenario: The app is killed
- **WHEN** the app uses such a new folder, and it crashes or is killed
- **THEN** the folder stays, and only the current user can open it

#### Scenario: A link in place of the folder
- **WHEN** the page starts and the cache folder's name is a symbolic link
- **THEN** the app doesn't follow it, and uses a new private folder

#### Scenario: Photo folder that contains the new folder
- **WHEN** the app uses a new private folder, and the user chooses a photo folder that contains it
- **THEN** the app refuses the photo folder, as it does for the usual cache folder

### Requirement: Thumbnails of faces are deleted only in the user's own folder
When the user deletes the face data, on the page or with `models remove people`, the app SHALL delete thumbnails of faces only if the cache folder and the folder for faces in it are real folders and, on systems with user ids, belong to the current user. Otherwise it SHALL delete nothing there and say so, and SHALL still delete the rest of the face data.

#### Scenario: A link in place of the cache folder
- **WHEN** the cache folder's name is a symbolic link, and the user runs `models remove people`
- **THEN** nothing is deleted where the link leads to, and the link stays
- **AND** the command says which folder it left as it is and why, and the exit code is 1

#### Scenario: Folder of another user
- **WHEN** the cache folder, or the folder for faces in it, belongs to another user, and the user deletes the face data
- **THEN** nothing in it is deleted, and the app says so

#### Scenario: The user's own folder
- **WHEN** both folders are the user's own
- **THEN** the thumbnails of faces are deleted, and other thumbnails and previews are kept

#### Scenario: The page uses a new folder
- **WHEN** the page uses another folder because the usual one can't be private, and the user deletes the face data on the page
- **THEN** the thumbnails of faces in that new folder are deleted
