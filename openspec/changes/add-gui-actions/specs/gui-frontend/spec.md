# Spec Delta

## REMOVED Requirements

### Requirement: The window is read-only and shares the engine
**Reason**: The window now performs updates, sign-ins and installs, so the
read-only guarantee no longer describes it. Its intent — the window holds no
private copy of the engine's work — is carried forward by "The window performs
actions only through the engine".
**Migration**: Use the ADDED requirements below: the window performs actions only
through the engine, and the four action requirements describe what it can do.

## ADDED Requirements

### Requirement: The window performs actions only through the engine

The window SHALL act only by calling the engine functions the command line uses,
and SHALL NOT implement its own authentication, download, verification or install
logic, nor write the updater's state or credentials directly. It SHALL read the
same state file, credentials and health verdict as the command line, so the two
never disagree about the facts.

#### Scenario: Acting goes through the engine
- **WHEN** the owner starts an update, signs in, rolls back or installs a file
- **THEN** the work is performed by the same engine call the CLI uses, and the
  window only renders the result

#### Scenario: State matches the command line
- **WHEN** the window and `morningdaw-update status` are compared
- **THEN** they report the same installed version, newest version, account and
  health verdict

### Requirement: The window can run an update

The window SHALL offer an update action that performs the full pipeline — check,
sign in, download, verify, install — and SHALL report progress while it runs and
the outcome when it ends.

#### Scenario: Update succeeds
- **WHEN** the owner starts an update and a newer build installs
- **THEN** the window reports the installed version and the health badge reflects
  the successful run without a relaunch

#### Scenario: Nothing to update
- **WHEN** the owner starts an update while the installed build is current
- **THEN** the window says so and changes nothing

#### Scenario: The window stays usable
- **WHEN** an update is downloading or installing
- **THEN** the window remains responsive and shows how far the download has got

#### Scenario: Update fails
- **WHEN** the update cannot complete — no network, refused elevation, failed
  installer
- **THEN** the window reports the failure in the same words the CLI would, and
  the recorded state is left as the engine left it

### Requirement: A second-factor challenge is answered in the window

When the account needs a second-factor code, the window SHALL ask for it in a
dialog and continue the same run with the answer, without requiring a terminal.

#### Scenario: Code required during an update
- **WHEN** signing in during an update returns a second-factor challenge
- **THEN** the window asks for the code and, once entered, completes the update

#### Scenario: Code dialog dismissed
- **WHEN** the owner closes the code dialog without entering anything
- **THEN** the run ends as a failure saying the code was not supplied, and
  nothing is installed

### Requirement: The window can sign in

The window SHALL collect email, password and an optional second-factor code, pass
them to the engine, and store the credentials the same way the CLI does.

#### Scenario: Successful sign-in
- **WHEN** the owner enters valid credentials in the window
- **THEN** the account line updates and the credentials are available to the
  scheduled task

#### Scenario: Wrong credentials
- **WHEN** the owner enters credentials the store rejects
- **THEN** the window reports the failure and does not store them

### Requirement: The window can roll back or install a chosen file

The window SHALL list the installers kept on disk and reinstall the one chosen,
and SHALL allow installing a zip the owner selects. Both SHALL verify before
installing, and both SHALL confirm before doing so.

#### Scenario: Rolling back
- **WHEN** the owner picks a kept installer and confirms
- **THEN** that build is installed and the window reports the resulting version

#### Scenario: A file that is not a build
- **WHEN** the owner selects a file that fails verification
- **THEN** the window reports the failure and installs nothing

#### Scenario: Nothing kept
- **WHEN** the owner asks to roll back and no installer is kept
- **THEN** the window says so and offers no install