# Spec Delta

## MODIFIED Requirements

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
