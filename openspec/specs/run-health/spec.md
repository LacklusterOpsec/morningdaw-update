# run-health Specification

## Purpose

Keeps the person who owns an unattended MorningDAW install informed when the
updater stops doing its job, so a silent failure cannot pass for an up-to-date
system.

## Requirements

### Requirement: Unhealthy run outcomes are reported to the owner

The updater SHALL classify every completed automatic run as either healthy
(nothing to do, or an update was installed) or unhealthy (the run errored, the
run required an interactive step it could not perform, or the run was deferred
past its retry window). The updater SHALL notify the owner when a run is
unhealthy.

#### Scenario: Error at night
- **WHEN** a scheduled run ends because signing in, downloading, verifying or
  installing failed
- **THEN** the owner is notified that the update did not happen, and the
  notification names the failing step

#### Scenario: Interactive step unavailable
- **WHEN** a scheduled run ends because the account requires a second factor the
  unattended run cannot supply
- **THEN** the owner is notified that a manual sign-in is needed

#### Scenario: Quiet success
- **WHEN** a run finds nothing to install, or installs the new build successfully
- **THEN** no notification is produced

### Requirement: A run that never succeeds is unhealthy

The updater SHALL treat the absence of a successful run for longer than a
configurable staleness window (default: 7 days) as an unhealthy condition, even
when individual runs report no error.

#### Scenario: Task stopped firing
- **WHEN** the last successful run is older than the staleness window
- **THEN** the owner is notified once that the updater has not completed
  successfully within that window

#### Scenario: Daemon never restarted
- **WHEN** the machine was off, or the account was signed out, across the whole
  window and the first run after that succeeds
- **THEN** the staleness condition clears without notifying

### Requirement: Notification states what to do next

Each notification SHALL identify the installed version, the newest version known
to the updater, the reason for the failure in plain language, and the path of the
log that contains the detail.

#### Scenario: Reading the notification cold
- **WHEN** the owner sees the notification without any other context
- **THEN** it is clear whether MorningDAW is behind, why, and what single action
  unblocks the next run

### Requirement: Repeated identical failures do not repeat notifications

The updater SHALL suppress notification of a failure that is identical to the
previously notified failure until either the failure changes or a configurable
reminder interval (default: 3 days) elapses.

#### Scenario: Broken for a week
- **WHEN** the same failure occurs on five consecutive daily runs
- **THEN** the owner is notified on the first occurrence and again only when the
  reminder interval elapses

#### Scenario: Failure changes
- **WHEN** a different step fails while an earlier failure is still unreported-as-changed
- **THEN** the owner is notified about the new failure immediately

### Requirement: Health is inspectable without waiting for a notification

The updater SHALL report, on demand, when the last successful run happened, how
many consecutive runs have failed, and an overall healthy or unhealthy verdict.

#### Scenario: Asking for status
- **WHEN** the owner runs the status command or opens the control panel
- **THEN** the health verdict and the last successful run time are shown

### Requirement: Notification never changes the outcome of a run

Producing a notification SHALL NOT alter the run's exit code, suppress an
install that would otherwise happen, or turn a successful run into a failed one,
and a notification that cannot be delivered SHALL be recorded in the log without
aborting the run. The owner SHALL be able to suppress notifications for a single
invocation.

#### Scenario: Notification channel unavailable
- **WHEN** the notification cannot be displayed
- **THEN** the run still exits with the code its work produced, and the log
  records the delivery failure

#### Scenario: Opting out
- **WHEN** a run is started with notifications suppressed
- **THEN** no notification is produced and no suppression state is recorded, so
  the next unsuppressed run still reports the outstanding failure
