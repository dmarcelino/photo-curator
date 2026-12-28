# app-data Specification

## Purpose

Keeps the app's own data, such as measurements and the user's decisions, in one permanent and private place, so that nothing is lost by a restart, a cleanup or a second running copy.

## Requirements

### Requirement: Permanent data folder
The app SHALL keep measurements, manual marks and run records in the usual folder for application data of the operating system, and SHALL let the user choose another folder with an environment variable.

#### Scenario: Temporary files are cleaned up
- **WHEN** the system deletes its temporary files
- **THEN** measurements, manual marks and run records are still there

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
