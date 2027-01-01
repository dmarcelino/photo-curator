# local-access Specification

## Purpose
Says which requests the local app accepts, so that no other website can use it, and no page that another program serves on the same computer, except one on port 80.

## Requirements

### Requirement: Only requests to the app's own address
The app SHALL refuse every request, with HTTP 403 and without doing anything, whose header `Host` is not `127.0.0.1` or `localhost`, with the app's port or without a port.

#### Scenario: The app's address
- **WHEN** a request has the `Host` `127.0.0.1` or `localhost` with the app's port, in upper or lower case
- **THEN** the app answers it

#### Scenario: Another name for this computer
- **WHEN** a request reaches the app with the name of another site in `Host`, as after DNS rebinding
- **THEN** the answer is 403

#### Scenario: Another port in Host
- **WHEN** a request has `127.0.0.1` with another port than the app's in `Host`
- **THEN** the answer is 403

### Requirement: Only requests from the app's own page
The app SHALL refuse every request, with HTTP 403 and without doing anything, whose header `Origin` doesn't begin with `http://`, or doesn't name `127.0.0.1` or `localhost` with the app's port. A request without `Origin` SHALL be accepted. An `Origin` without a port SHALL be refused, unless the app's own port is 80: a browser leaves out the port 80, so that is a page which another program serves on this computer.

#### Scenario: The app's own page
- **WHEN** the page that the app serves sends a request, with the app's address and port in `Origin`
- **THEN** the app answers it

#### Scenario: Another website
- **WHEN** a request has the address of another website in `Origin`
- **THEN** the answer is 403, and nothing that the app remembers has changed

#### Scenario: A page on another port of this computer
- **WHEN** a request has `http://127.0.0.1` or `http://localhost` with another port than the app's in `Origin`
- **THEN** the answer is 403, and nothing that the app remembers has changed

#### Scenario: Origin without a port
- **WHEN** a request has `http://127.0.0.1` or `http://localhost` in `Origin`
- **THEN** the answer is 403, and nothing that the app remembers has changed

#### Scenario: Page on port 80
- **WHEN** another program serves a page at `http://localhost`, and that page asks the app to stop a step or to delete the face data
- **THEN** the answer is 403: the step goes on, and the face data is kept

#### Scenario: Another scheme
- **WHEN** a request has the app's address with another scheme in `Origin`, such as `https://localhost` or `file://127.0.0.1`
- **THEN** the answer is 403, and nothing that the app remembers has changed

#### Scenario: No origin
- **WHEN** a request has `null` in `Origin`
- **THEN** the answer is 403

#### Scenario: Command line
- **WHEN** `python -m curator run` processes a folder
- **THEN** none of this applies, because the command sends no requests to the app
