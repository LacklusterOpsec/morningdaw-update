# Tasks

## 1. Health model in the engine

- [ ] 1.1 Add `last_success`, `consecutive_failures`, `last_notified_fingerprint` and `last_notified_at` to `State` with defaults that keep an old `state.json` loadable; verify by loading a copy of the current state file and asserting the new fields are `None`/`0`
- [ ] 1.2 Add `record_outcome(state, code)` that sets `last_success` + clears the failure streak on `EXIT_OK`/`EXIT_UPDATED` and increments `consecutive_failures` otherwise; verify with unit tests covering all five exit codes
- [ ] 1.3 Add `assess_health(state, now=None)` returning verdict, reason, and fingerprint, including the staleness window from `MORNINGDAW_STALE_DAYS` (default 7); verify with unit tests for healthy, failing, stale, and just-cleared cases using an injected `now`

## 2. Notification delivery

- [ ] 2.1 Add `notify(title, message)` that writes a Windows event log entry and, when an interactive session exists, raises a toast through PowerShell `NotifyIcon`, each attempt wrapped so one failure cannot suppress the other; verify by calling it directly and confirming the log line in Event Viewer, then by forcing the toast helper to fail and confirming the run is unaffected
- [ ] 2.2 Add the dedup/reminder policy: notify only when the fingerprint changes or `MORNINGDAW_REMIND_DAYS` (default 3) has elapsed since `last_notified_at`, and record what was notified; verify with unit tests for first failure, identical repeat, changed failure, and reminder elapsing
- [ ] 2.3 Add `MORNINGDAW_NO_NOTIFY=1` handling that suppresses delivery without recording notification state; verify with a unit test that the next unsuppressed call still notifies

## 3. Wiring it into `run`

- [ ] 3.1 Call `record_outcome` and `maybe_notify` on every `cmd_run` exit path, keeping the returned exit code identical to today's; verify by asserting `cmd_run`'s return value for each path in tests, and by comparing `logs/run-*.log` before and after a dry run
- [ ] 3.2 Add `--no-notify` to the `run` subcommand and thread it through; verify `run --dry-run --no-notify` exits with the same code as `run --dry-run` and produces no notification
- [ ] 3.3 Ensure a notification that raises cannot change the exit code or abort an install: verify with a unit test that injects a raising notifier into a full successful run and asserts `EXIT_UPDATED`

## 4. Making health visible

- [ ] 4.1 Add health rows to `cmd_status` output: verdict, last successful run, consecutive failures; verify the status command shows "unhealthy" against a state with a stale `last_success`, and "healthy" after a fresh success
- [ ] 4.2 Show the same verdict in the TUI status pane, from `assess_health`, without notifying; verify by opening the control panel against the same two states and confirming the wording matches `status`

## 5. Documentation

- [ ] 5.1 Add a "Being told when it breaks" section to `README.md` covering the notification channels, the two environment variables, the reminder policy and `--no-notify`; verify every command and variable named in it works as written
- [ ] 5.2 Note in `README.md` that a machine with no logged-on session receives the event log entry only; verify against the actual behaviour with the desktop session locked or absent

## 6. Integration check

- [ ] 6.1 Force the unhealthy path end to end: back up `state.json`, set `last_success` nine days in the past, run the scheduled command, and confirm one notification, a `status` verdict of unhealthy, and an unchanged exit code; then restore the backup and confirm a clean run notifies nothing

## Workflow follow-up

- Ask for review of this plan before applying.
- Archive the change once the tasks above are complete and verified.
- Future goal, not part of this change: an off-box delivery channel (email or
  webhook/push) behind the same notification seam, so failures reach the owner
  when no session is logged on. Spec it as its own change; do not widen this one.
