# gui-frontend Specification

## Purpose

Gives the updater a window for the parts of its job you want to look at, without
requiring a terminal and without a second copy of the engine's state.

## Requirements

### Requirement: The window shows the current state on open

On opening, the window SHALL display the installed version, the newest version
the updater knows about, any pending install, whether MorningDAW is running, the
signed-in account, and the health verdict with the time of the last successful
run.

#### Scenario: Opening on a healthy install
- **WHEN** the window is opened while the updater is healthy
- **THEN** the installed and newest versions are visible, and the health line
  reads healthy with the last success time

#### Scenario: Opening after a failed run
- **WHEN** the window is opened while the updater's last run failed
- **THEN** the health line reads unhealthy and names the reason

#### Scenario: Nothing recorded yet
- **WHEN** the window is opened on a machine that has never completed a run
- **THEN** the window says so rather than showing blank fields

### Requirement: The window refreshes without being restarted

The window SHALL re-read local state on demand and on a timer, so a scheduled run
that finished while the window was open becomes visible without relaunching it.

#### Scenario: Scheduled run finishes while the window is open
- **WHEN** the daily task completes and the window's timer fires
- **THEN** the displayed last-success time and versions update

### Requirement: Checking for updates does not block the window

The window SHALL perform its feed check without freezing the interface, and SHALL
report the result in the window: a newer version available, or that the installed
version is current.

#### Scenario: Check finds a newer build
- **WHEN** the owner presses check and the feed reports a newer version
- **THEN** the window reports the newer version as available

#### Scenario: Check finds nothing new
- **WHEN** the owner presses check and the feed reports the installed version
- **THEN** the window says the install is current

#### Scenario: Check is slow
- **WHEN** the feed takes seconds to answer
- **THEN** the window stays responsive and shows that a check is in progress

### Requirement: Release notes are readable in the window

The window SHALL display the release notes of the newest build, so the owner can
decide whether an update is worth taking without leaving for a browser.

#### Scenario: Showing notes
- **WHEN** the owner asks for the changelog
- **THEN** the notes for the newest build appear in the window

### Requirement: Failures are reported in the window

A failed check, an unreachable feed, or a malformed response SHALL be shown in
the window as a readable message. The window SHALL NOT close, crash, or present a
Python traceback to its user.

#### Scenario: Offline
- **WHEN** the machine has no network and the owner presses check
- **THEN** the window reports that the check could not be completed and remains
  usable

### Requirement: Only one window runs per session

A second launch SHALL detect the first window and exit, telling the owner the
window is already open rather than opening a duplicate.

#### Scenario: Double click twice
- **WHEN** the owner launches the window while one is already open
- **THEN** no second window appears and the message says it is already running

### Requirement: The window is read-only and shares the engine

The window SHALL NOT install, download, sign in, register tasks, or write the
updater's state or credentials. It SHALL read the same state file, credentials
and health verdict as the command line, so the two can never disagree about the
facts.

#### Scenario: Nothing to click that installs
- **WHEN** the owner looks at the window's controls
- **THEN** there is no control that installs, downloads, or changes the account

#### Scenario: State matches the command line
- **WHEN** the window and `morningdaw-update status` are compared
- **THEN** they report the same installed version, newest version, account and
  health verdict
