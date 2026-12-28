# offline-operation Specification

## Purpose

Keeps the app fully usable without an internet connection, and keeps details about the user's photos from reaching any external service.

## Requirements

### Requirement: No external requests
The app and its page SHALL NOT send requests to any host other than the local app itself. The only exception is the command that installs a model, which SHALL contact only the hosts that provide the model files, and only when the user runs it.

#### Scenario: Use without a network
- **WHEN** the user culls, dedups, ranks, views and exports photos without a network connection
- **THEN** everything works and no part of the page is missing

#### Scenario: External content is blocked
- **WHEN** the page is loaded
- **THEN** its security policy allows images, scripts, styles and connections from the local app only

#### Scenario: People without a network
- **WHEN** the model files are installed and the user runs People without a network connection
- **THEN** it works completely

#### Scenario: Missing model
- **WHEN** a feature needs a model that is not installed
- **THEN** the app says so and sends no request

#### Scenario: Installing a model
- **WHEN** the user runs the command that installs a model
- **THEN** its requests contain nothing about the user, the photos or the folders

### Requirement: Location is shown without a map service
The app SHALL show a photo's GPS coordinates as plain text, without a map and without a link to an external map service.

#### Scenario: Photo with GPS data
- **WHEN** the user opens the details of a photo that has GPS coordinates
- **THEN** the coordinates are shown as text, and no request or link contains them outside the local app
