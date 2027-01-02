# app-data Specification

## Purpose

Keeps the app's own data, such as measurements and the user's decisions, in one permanent and private place, so that nothing is lost by a restart, a cleanup or a second running copy.

## Requirements

### Requirement: Permanent data folder
The app SHALL keep measurements, manual marks, the photos that the user included or removed, and run records in the usual folder for application data of the operating system, and SHALL let the user choose another folder with an environment variable.

#### Scenario: Temporary files are cleaned up
- **WHEN** the system deletes its temporary files
- **THEN** measurements, manual marks, included and removed photos and run records are still there

#### Scenario: Other data folder
- **WHEN** the environment variable names another folder
- **THEN** the page and the command line keep their data there and leave the usual folder alone

### Requirement: Private data folder
The app SHALL create its data folder so that other users of the computer can't read it, on systems that support this. It SHALL keep no copies of photos in it.

#### Scenario: New data folder on macOS or Linux
- **WHEN** the app starts for the first time
- **THEN** only the current user can open the data folder

### Requirement: Damaged data
If the saved data is damaged, the app SHALL keep the damaged file under another name, start with empty data, and tell the user.

#### Scenario: Damaged file
- **WHEN** the app starts and its data can't be read as valid data
- **THEN** it works with empty data, and the message names the file that was kept

### Requirement: Updates of the app
A newer version of the app SHALL take over data from older versions. A version that finds data from a newer one SHALL leave it unchanged and say that a newer version is needed.

#### Scenario: Older data
- **WHEN** a version with a new data format starts with older data
- **THEN** manual marks and all measurements that are still valid are kept

#### Scenario: Newer data
- **WHEN** an older version starts with data from a newer one
- **THEN** it doesn't start working, the message explains why, and the data is unchanged

#### Scenario: Data from before photos could be included
- **WHEN** this version starts with data of the format before it
- **THEN** marks, ignored faces, accepted crops and brighter versions, measurements and run records are as before, and no photo is included or removed

### Requirement: Use by two programs at once
The page and the command line SHALL be able to use the saved data at the same time, also for the same photo folder.

#### Scenario: Same folder in both
- **WHEN** the command line processes a folder that the page is processing too
- **THEN** both finish with the same results as when they run one after the other

### Requirement: Data folder that can't be used
If the app can't write to its data folder, it SHALL say so and name the folder before it starts processing.

#### Scenario: No write permission
- **WHEN** the data folder can't be written to and the user starts a step or a command line run
- **THEN** the run doesn't start, and the message names the folder and the problem

### Requirement: Private cache folder
When the page starts, the app SHALL make the folder for thumbnails and previews private to the current user, on systems that support this, also if the folder exists already. When that folder is gone while the page runs, the app SHALL create it again in the same way as soon as it needs it.

#### Scenario: New cache folder on macOS or Linux
- **WHEN** the page starts and the cache folder doesn't exist
- **THEN** it exists afterwards, and only the current user can open it

#### Scenario: Existing folder that others can open
- **WHEN** the page starts and the cache folder exists from an earlier version, open to other users
- **THEN** only the current user can open it afterwards, and the thumbnails in it are still used

#### Scenario: The system removes the folder while the page runs
- **WHEN** the page runs, the system cleans its temporary folder and removes the cache folder, and the page asks for a thumbnail, a preview or the thumbnail of a face
- **THEN** the app creates the folder again, only the current user can open it, and the page gets the picture without a restart

#### Scenario: The removed folder can't be private again
- **WHEN** the cache folder is gone while the page runs, and it can't be created again as a folder of the current user
- **THEN** the app says so in its log, and makes no thumbnail or preview for that request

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
