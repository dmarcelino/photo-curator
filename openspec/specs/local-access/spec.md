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
The app SHALL refuse every request, with HTTP 403 and without doing anything, whose header `Origin` doesn't begin with `http://`, or names another host or another port than those it accepts in `Host`. A request without `Origin` SHALL be accepted, and so SHALL one whose `Origin` is `http://127.0.0.1` or `http://localhost` without a port. A browser sends that for a page on port 80 of this computer, so such a page can send the app the requests that need no JSON content.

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
- **THEN** the app answers it, as it does for a `Host` without a port

#### Scenario: Page on port 80
- **WHEN** another program serves a page at `http://localhost`, and that page asks the app to stop a step or to delete the face data
- **THEN** the app does it, because those requests need no JSON content
- **AND** a request that needs JSON content, such as the start of a step, is refused by the browser or, if it comes as another kind of content, by the app

#### Scenario: Another scheme
- **WHEN** a request has the app's address with another scheme in `Origin`, such as `https://localhost` or `file://127.0.0.1`
- **THEN** the answer is 403, and nothing that the app remembers has changed

#### Scenario: No origin
- **WHEN** a request has `null` in `Origin`
- **THEN** the answer is 403

#### Scenario: Command line
- **WHEN** `python -m curator run` processes a folder
- **THEN** none of this applies, because the command sends no requests to the app
