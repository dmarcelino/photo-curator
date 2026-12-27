# offline-operation Specification

## Purpose

Keeps the app fully usable without an internet connection, and keeps details about the user's photos from reaching any external service.

## Requirements

### Requirement: No external requests
The app and its page SHALL NOT send requests to any host other than the local app itself.

#### Scenario: Use without a network
- **WHEN** the user culls, dedups, ranks, views and exports photos without a network connection
- **THEN** everything works and no part of the page is missing

#### Scenario: External content is blocked
- **WHEN** the page is loaded
- **THEN** its security policy allows images, scripts, styles and connections from the local app only

### Requirement: Location is shown without a map service
The app SHALL show a photo's GPS coordinates as plain text, without a map and without a link to an external map service.

#### Scenario: Photo with GPS data
- **WHEN** the user opens the details of a photo that has GPS coordinates
- **THEN** the coordinates are shown as text, and no request or link contains them outside the local app
