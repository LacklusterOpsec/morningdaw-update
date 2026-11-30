# Design

## Context

See `proposal.md` — Why. Relevant current state:

- `cmd_run` already knows the terminal outcome and returns one of five exit codes;
  `main()` maps failures to `30` and catches `UpdaterError` for the non-`run`
  commands.
- `State` is a dataclass persisted to `%LOCALAPPDATA%\morningdaw-update\state.json`,
  written atomically, with `history` already capped at 40 entries. `State.load`
  ignores fields it does not know, so added fields need no migration.
- The scheduled task runs `run --quiet` as the logged-on user with
  `RunLevel Highest`, so an interactive desktop session exists when it fires.
- The engine must stay importable without Textual; the TUI is a separate module
  that calls back into the engine.
- There are no third-party notification libraries on the machine, and this change
  is not allowed to add one.

## Goals / Non-Goals

**Goals:**

- One place decides "healthy or not", used by both the notification and the UI,
  so the two can never disagree.
- Notifications work with what is already installed: PowerShell, .NET, the
  Windows event log.
- A broken notification path is inert: it logs and the run behaves as before.

**Non-Goals:**

- Delivery when nobody is logged on. There is no service, no email, no webhook;
  a machine with no interactive session gets the event log line only.
- Retrying notifications after the fact, or a notification queue.
- Changing any exit code, log format, or the `run --quiet` contract.

## Decisions

**1. Health is derived from `state.json`, not from Task Scheduler.**
Two fields carry it: `last_success` (ISO timestamp) and `consecutive_failures`.
A single `assess_health(state, now)` returns a verdict (`healthy` / `unhealthy`)
plus a reason and a fingerprint. Everything else — toast, event log, TUI,
`status` — renders that verdict.
The verdict is taken twice: once **before** the run mutates the counters, and once
after. The run's own outcome decides whether to notify; the pre-run verdict is
passed along so a long gap can be named in the message. This is what lets a
successful run after an outage clear silently (spec scenario "Daemon never
restarted") while a failing run after the same gap still says how long the gap
was.
*Alternatives:* querying Task Scheduler's last result (cannot see install-time
failures, and the deferred case reports `0`); inferring from log files (fragile
parsing).

**2. Notify on the transition, not on every failure.**
The fingerprint is a hash of `(exit code, failing step, last_error)`. A
notification is emitted when the fingerprint differs from `last_notified
.fingerprint`, or when the reminder interval has elapsed since
`last_notified.at`. Same failure every night stays quiet after the first.
*Alternatives:* notify every run (spam, gets ignored, which is the failure mode
we are fixing); notify only on state change (a permanently broken install goes
silent again after the first popup).

**3. Two channels, one of which always works.**
`notify()` writes a Windows event log entry under source `MorningDAW Update`
first (never interactive, no dependencies), then attempts a toast via
`System.Windows.Forms.NotifyIcon` in a short-lived PowerShell process. The toast
is skipped when no interactive session is available. Both are best effort and
independently wrapped, so one failing does not suppress the other.
*Alternatives:* `BurntToast` module (third-party, not installed); `msg.exe`
(blocked on Home editions, and obtrusive); a tray icon kept alive by a resident
process (defeats the point of a task that exits).

**4. Notification fires only for `run`.**
`cmd_run` calls `record_outcome()` and then `maybe_notify()` on every exit path.
`check`, `install`, `rollback`, `status` and the TUI inherit the existing
behaviour and never notify — a human is present by definition.
*Alternatives:* notifying from `main()` for every command (a manual `check` on a
plane would produce a stale-health popup).

**5. The staleness check runs at the end of a run, and is readable any time.**
`assess_health` flags staleness when `now - last_success` exceeds the window.
`status` and the TUI call the same function but never notify, because they are
already the answer to "tell me".
*Alternatives:* a separate watchdog task (second scheduled task, more moving
parts, duplicated state).

**6. Tuning is by environment variable, not a config file.**
`MORNINGDAW_STALE_DAYS` (7), `MORNINGDAW_REMIND_DAYS` (3),
`MORNINGDAW_NO_NOTIFY=1`, read at call time. The scheduler can override them
without a file to keep in sync, and tests can set them without touching disk.
*Alternatives:* `state.json` keys (state is runtime data, not settings);
`openspec/config.yaml` (belongs to the spec tool, not the app).

**7. `--no-notify` is stateless.**
It suppresses delivery for that invocation and writes nothing, so the next
unsuppressed run still reports the outstanding failure. This is what makes the
flag safe to use while debugging.

## Risks / Trade-offs

- **Toast invisible when the session is locked** → the event log line is always
  written first and `status` reports the verdict, so the signal survives.
- **A false "healthy" after a long outage** (no runs at all, then one success)
  → staleness clears on the first success, which is the honest outcome; the
  outage itself is visible in `history`.
- **PowerShell startup cost** (~200–400 ms) on every unhealthy run only, never on
  success.
- **Event log source registration** needs admin once; the task already runs
  elevated, and when it is unavailable the code falls back to a source-less
  application log write rather than failing.
- **Dedup hides a worsening failure** if the message text stays identical while
  the cause changes → the fingerprint includes the failing step and exit code,
  and the reminder interval bounds the silence.

## Migration Plan

None required. New `State` fields default to `None`/`0`, old `state.json` files
load unchanged, and the first run after the upgrade establishes `last_success`.
Rolling back is reverting the commit: the extra fields are ignored by the old
code.

## Open Questions

None blocking. The reminder and staleness defaults are guesses that the first
month of real use will settle; both are environment overrides, so changing them
needs no code change.
