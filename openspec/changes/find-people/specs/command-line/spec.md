# Spec Delta

## ADDED Requirements

### Requirement: Installing people recognition
The command `models install people` SHALL say what it downloads, from where, how large it is and under which licences, and then install the model files without asking anything. It SHALL install only files that are exactly the expected ones.

#### Scenario: First installation
- **WHEN** the user runs the command with a network connection
- **THEN** the files are installed in the app's data folder, and People works without another step

#### Scenario: Already installed
- **WHEN** the correct files are already installed
- **THEN** the command says so, downloads nothing and ends with 0

#### Scenario: Unexpected file
- **WHEN** a downloaded file differs from the expected one
- **THEN** it is not installed, the message names the file, and the exit code is 1

#### Scenario: No network or interrupted
- **WHEN** the download fails or the user interrupts it
- **THEN** no incomplete file is used later, and the message says how to try again

#### Scenario: Files from a folder
- **WHEN** the user gives a folder that contains the model files
- **THEN** they are checked and installed from there without a network connection

### Requirement: Removing people recognition
The command `models remove people` SHALL delete the model files, all saved face data and the face thumbnails, and nothing else.

#### Scenario: Remove
- **WHEN** the user runs the command after using People
- **THEN** it says what was deleted, manual marks and other measurements are kept, and the exit code is 0

#### Scenario: Nothing to remove
- **WHEN** people recognition was never installed or used
- **THEN** the command says so and ends with 0

## MODIFIED Requirements

### Requirement: Checking the installation
The command `doctor` SHALL report the app and Python versions, whether RAW and HEIC photos can be read, whether the data folder can be used, and whether people recognition is installed. It SHALL NOT open any photo of the user.

#### Scenario: Everything works
- **WHEN** all checks pass
- **THEN** each check is listed as passed and the exit code is 0

#### Scenario: RAW support is missing
- **WHEN** RAW photos can't be read on this computer
- **THEN** this is shown as a warning with what to do about it, and the exit code is 0

#### Scenario: Data folder can't be used
- **WHEN** the data folder can't be written to
- **THEN** the check fails, names the folder, and the exit code is 1

#### Scenario: People recognition is not installed
- **WHEN** the model files are not installed
- **THEN** the check passes, says that this is optional, and names the command that installs them

#### Scenario: People recognition is damaged
- **WHEN** a model file is incomplete or was changed
- **THEN** this is shown as a warning with what to do about it, and the exit code is 0
