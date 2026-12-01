# Spec Delta

## Purpose

Lets the updater keep MorningDAW current on macOS and Linux, using each
platform's own way of finding a version, applying a build, scheduling work and
telling the owner when something breaks.

## ADDED Requirements

### Requirement: The build is chosen for the platform in use

The updater SHALL select the library entry that matches the platform it is
running on, and SHALL NOT fall back to another platform's build.

#### Scenario: Windows machine
- **WHEN** the updater runs on Windows
- **THEN** it uses the Windows entry and its installer payload

#### Scenario: Linux machine
- **WHEN** the updater runs on Linux
- **THEN** it uses the Linux entry and its archive payload

#### Scenario: No build for this platform
- **WHEN** the account's library has no entry for the platform in use
- **THEN** the run fails with a message naming the platform, and nothing is
  downloaded or installed

### Requirement: The installed version is reported, or reported as unknown

The updater SHALL determine the installed version using a source that exists on
the platform, and SHALL say the version is unknown rather than guessing when no
such source exists.

#### Scenario: Version available from the platform
- **WHEN** the platform records the installed version in a place the updater can
  read
- **THEN** that version is used for the update decision and shown by status

#### Scenario: No version metadata
- **WHEN** the payload ships no version metadata and the platform records none
- **THEN** the updater reports the version as unknown and does not claim the
  install is current

### Requirement: Each payload shape is applied by its own method

The updater SHALL apply a build according to its shape — a vendor installer, a
portable directory, or a package — after verifying its integrity, and SHALL use
the same success and failure contract on every platform.

#### Scenario: Windows installer
- **WHEN** the payload is a vendor installer executable
- **THEN** it is run silently and its exit status decides success

#### Scenario: Linux portable directory
- **WHEN** the payload is a directory archive
- **THEN** it is unpacked into the install location and the previous copy is not
  left half-replaced

#### Scenario: macOS package
- **WHEN** the payload is a macOS installer package
- **THEN** it is installed through the system installer and a refusal or failure
  is reported as a failure, not as installed

#### Scenario: Corrupt download
- **WHEN** the payload fails integrity verification
- **THEN** it is not applied and the run is reported as failed

### Requirement: Unattended runs are scheduled with the platform's scheduler

The updater SHALL register and remove a daily unattended run using the
scheduling mechanism that platform provides, and a run started that way SHALL
carry the same exit-code meaning on every platform.

#### Scenario: Registering the daily run
- **WHEN** the owner asks for the daily update on a supported platform
- **THEN** a daily trigger is registered with that platform's scheduler

#### Scenario: Removing the daily run
- **WHEN** the owner removes the schedule
- **THEN** no scheduled run remains on that platform

### Requirement: Failure reporting keeps its meaning across platforms

The updater SHALL keep the same definition of a healthy or unhealthy run on every
platform, and SHALL deliver the notification through a mechanism the platform
has, falling back to the log when none is available.

#### Scenario: Desktop notification available
- **WHEN** an unhealthy run finishes where the platform can show a desktop
  notification
- **THEN** the owner is notified with the same information as on Windows

#### Scenario: No notification channel
- **WHEN** no notification mechanism is available
- **THEN** the run is still recorded and the reason is written to the log

### Requirement: Unsupported platforms are refused, not guessed at

The updater SHALL refuse to run on a platform it does not support, with a message
that names the platform, instead of attempting an install by assumption.

#### Scenario: Running somewhere unexpected
- **WHEN** the updater runs on a platform it has no implementation for
- **THEN** it exits as a failure with an explanation and changes nothing