# install-execution Specification

## Purpose

Runs the vendor's installer and decides, truthfully, whether the update
happened — including what a refused elevation or a cancelled setup means.

## Requirements

### Requirement: The installer's exit status decides success

The updater SHALL treat the vendor installer's exit status as the authoritative
outcome of an install: zero means installed, and any non-zero status means the
install did not happen.

#### Scenario: Installer succeeds
- **WHEN** the installer exits with status zero
- **THEN** the run is reported as an install and the installed version is read
  back from the system

#### Scenario: Installer reports a cancelled setup
- **WHEN** the installer exits with Inno Setup's "user cancelled" status
- **THEN** the run is reported as a failure, not an install

#### Scenario: Installer fails
- **WHEN** the installer exits with a non-zero status such as fatal error or
  insufficient disk space
- **THEN** the run is reported as a failure, not an install

### Requirement: A refused elevation is a failure

When the updater is not already privileged and must ask for elevation, declining
that request SHALL be reported as a failure. It SHALL NOT be recorded as a
successful install.

#### Scenario: User declines the elevation prompt
- **WHEN** the elevation prompt is dismissed without granting permission
- **THEN** the run ends in the failure state with an error explaining that
  elevation was refused, and nothing is recorded as installed

#### Scenario: Elevation is never granted on an unattended run
- **WHEN** an unattended run cannot elevate because no one can answer the prompt
- **THEN** the run ends in the failure state, and the next run still considers
  the update outstanding

### Requirement: The updater waits for the installer to finish

The updater SHALL NOT conclude an install while the installer process is still
running, and SHALL NOT use a version comparison as a substitute for waiting.
This applies when the target version already equals the installed version, as in
a reinstall or a fire drill.

#### Scenario: Reinstalling the same version
- **WHEN** the target version equals the installed version and the installer is
  launched
- **THEN** the updater waits for that process to end before reporting anything

#### Scenario: Installer outlives the timeout
- **WHEN** the installer has not finished within the configured timeout
- **THEN** the run is reported as a failure rather than as installed

### Requirement: Failed installs leave recorded state untouched

After a failed or refused install the updater SHALL leave the recorded installed
version, build, location and pending version unchanged, so a later run retries
instead of assuming the update was applied.

#### Scenario: Failure after a downloaded update
- **WHEN** the installer fails after a newer build was downloaded
- **THEN** the recorded installed version still names the older build, and the
  pending update remains pending

#### Scenario: Next run after a refusal
- **WHEN** the following day's run finds the same newer version available
- **THEN** it attempts the install again rather than reporting that it is done
