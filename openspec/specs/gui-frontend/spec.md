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

### Requirement: The window uses fonts the platform provides

The window SHALL select its interface and monospace font families from the fonts
actually installed on the machine, preferring the Windows families and falling
back to families shipped with Linux desktops, so that its text has native metrics
rather than a substituted face.

#### Scenario: Opening on a desktop without Segoe UI
- **WHEN** the window opens on a Linux desktop that has no `Segoe UI` or `Consolas`
- **THEN** the labels, values and log use installed families, and the window shows
  the same facts it shows on Windows

#### Scenario: Opening on Windows
- **WHEN** the window opens where `Segoe UI` and `Consolas` are installed
- **THEN** those families are used, unchanged from the previous appearance

#### Scenario: No preferred family at all
- **WHEN** the window opens on a machine where none of the preferred families exist
- **THEN** it still opens, using the toolkit's own default families

### Requirement: Card values wrap to the card, not to a fixed width

The window SHALL wrap each card value at the width available inside that card and
SHALL re-wrap when the window is resized, so a value uses the room it has instead
of breaking at a width chosen for a different font.

#### Scenario: A long account address
- **WHEN** the signed-in address is wider than its card
- **THEN** it uses the full card width before breaking, and breaks only where the
  card itself runs out of room

#### Scenario: A long health reason
- **WHEN** the health verdict names a reason long enough to need several lines
- **THEN** it is wrapped to the card width and every line stays inside the card

#### Scenario: The window is resized
- **WHEN** the owner changes the width of the window
- **THEN** the values re-wrap to the new card width without a relaunch

### Requirement: The window's own text is legible in any font

The window SHALL write its own labels, messages and action names with characters
the display can render, using ASCII punctuation where the toolkit cannot supply
the typographic form, so that no character appears as a placeholder box.

#### Scenario: A toolkit without Xft
- **WHEN** the toolkit reports that it is using core X fonts rather than Xft
- **THEN** dashes, ellipses, bullets and arrows in the window's own text are ASCII,
  and every character is legible

#### Scenario: Windows or an Xft desktop
- **WHEN** the toolkit has Xft, or is the Windows toolkit
- **THEN** the typographic characters are used as before

### Requirement: Every action stays reachable

The window SHALL size itself so that its action row fits, and SHALL NOT let the
owner shrink it below the width that row needs, so that no action is pushed out of
the window.

#### Scenario: Shrinking the window
- **WHEN** the owner shrinks the window as far as it will go
- **THEN** every action, including the one on the right, is still visible

#### Scenario: Opening where the fonts are wider
- **WHEN** the platform's fonts make the action row wider than the old fixed width
- **THEN** the window opens wide enough to show the whole row
