# Spec Delta

## MODIFIED Requirements

### Requirement: Permanent data folder
The app SHALL keep measurements, manual marks, the photos that the user included or removed, and run records in the usual folder for application data of the operating system, and SHALL let the user choose another folder with an environment variable.

#### Scenario: Temporary files are cleaned up
- **WHEN** the system deletes its temporary files
- **THEN** measurements, manual marks, included and removed photos and run records are still there

#### Scenario: Other data folder
- **WHEN** the environment variable names another folder
- **THEN** the page and the command line keep their data there and leave the usual folder alone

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
