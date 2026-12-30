# offline-operation Specification

## Purpose

Keeps the app fully usable without an internet connection, and keeps details about the user's photos from reaching any external service.

## Requirements

### Requirement: No external requests
The app and its page SHALL NOT send requests to any host other than the local app itself. The only exception is the installation of a model that isn't included. It SHALL contact only the hosts that provide the model files, and only after the user ran the command or pressed the button for it.

#### Scenario: Use without a network
- **WHEN** the user culls, dedups, ranks, views, looks for crops and exports photos without a network connection
- **THEN** everything works and no part of the page is missing

#### Scenario: External content is blocked
- **WHEN** the page is loaded
- **THEN** its security policy allows images, scripts, styles and connections from the local app only

#### Scenario: People without a network
- **WHEN** people recognition is installed and the user runs People without a network connection
- **THEN** it works completely

#### Scenario: Missing model
- **WHEN** a feature needs a model that is not installed
- **THEN** the app says so and sends no request until the user asks for the installation

#### Scenario: Installing a model
- **WHEN** the user installs a model with the command or on the page
- **THEN** the requests contain nothing about the user, the photos or the folders

#### Scenario: Another site asks for the installation
- **WHEN** another website that is open in the browser asks the local app to install a model
- **THEN** the app refuses and downloads nothing

### Requirement: Location is shown without a map service
The app SHALL show a photo's GPS coordinates as plain text, without a map and without a link to an external map service.

#### Scenario: Photo with GPS data
- **WHEN** the user opens the details of a photo that has GPS coordinates
- **THEN** the coordinates are shown as text, and no request or link contains them outside the local app

### Requirement: Included models
Every package of the app, and its source, SHALL include the models that find faces and bodies, together with their licences. The app SHALL use only files that are exactly the expected ones.

#### Scenario: New installation
- **WHEN** the user unpacks any package on a computer without a network connection
- **THEN** suggestions for crops can be used without installing anything

#### Scenario: Damaged file
- **WHEN** an included model file is missing, incomplete or was changed
- **THEN** the features that need it say so and advise to download Photo Curator again, and everything else works

#### Scenario: Files of an earlier version
- **WHEN** an earlier version of the app installed these models in the data folder
- **THEN** the app uses the included ones, whatever state the older files are in
