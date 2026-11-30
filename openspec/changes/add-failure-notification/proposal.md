# Proposal

## Why

The updater only tells you something went wrong by appending a line to a log file
you never open. A run that exits `30` (error) or `40` (2FA needed) looks exactly
like a healthy one: the scheduled task reports success to Task Scheduler, nothing
appears on screen, and the installed version quietly falls behind for weeks.

This is not hypothetical. A wrapper bug that made every scheduled run die with
argparse exit code 2 went unnoticed because nothing surfaced a failure — it was
found by reading code months later. The tool's whole job is to work while nobody
is watching, so "it worked" and "it silently stopped working" must not look the
same.

## What Changes

- A run that ends in a failure state notifies the account owner, instead of only
  writing to the log.
- Failure state becomes durable and visible: `status` and the TUI report the
  health of recent runs, not just the last error string.
- A staleness watchdog: if no run has succeeded within a configurable window
  (default 7 days), that counts as a failure even when the scheduled task
  technically keeps firing.
- Notification is local by default (Windows toast + Windows event log line) and
  requires no credentials, network access, or new dependencies.
- Notifications are rate limited so a permanently broken install cannot produce
  one popup per day forever.
- **Not** included in this change: email, webhooks, or any remote reporting.
  Those need secrets and a delivery path that does not exist here. Local delivery
  is accepted for now.

- **Future goal** (recorded here, deliberately not built in this change): an
  off-box delivery channel — email or a webhook/push notification — added behind
  the same notification seam, so a machine with no logged-on session can still
  reach the owner. It belongs in its own change, specced against `run-health`
  delivery rather than widened into this one.

## Capabilities

### New Capabilities

- `run-health`: decides whether the most recent update attempt succeeded, stale,
  or failed, and surfaces that judgement to the person who owns the install —
  covering the notification trigger, its contents, deduplication, and the
  staleness window.

### Modified Capabilities

<!-- none: openspec/specs is empty; this is the first capability -->

## Impact

- `morningdaw_update.py`: `State` gains health fields (`last_success`, failure
  streak, last notified fingerprint); `cmd_run` and `main` report terminal
  state to the new layer; new `notify`/`health` section; `status` output.
- `morningdaw_tui.py`: status pane shows health, so an interactive user sees the
  same verdict as the notification.
- `README.md`, `docs/api.md` untouched; README gains a "Being told when it
  breaks" section.
- Runtime: PowerShell `System.Windows.Forms.NotifyIcon` for the toast and
  `eventcreate`/`.NET EventLog` for the log line. No new Python dependencies, no
  `BurntToast` module, no admin rights beyond what the scheduled task already
  has.
- Behaviour change for scripts: exit codes stay as documented; a new
  `--no-notify` flag lets a caller suppress the popup.
