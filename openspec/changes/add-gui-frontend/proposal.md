# Proposal

## Why

The updater can only be driven from a console: you need to know the subcommand
vocabulary, remember which key does what in the Textual app, and the interface
dies when the terminal does. Someone who wants to glance at status or kick off an
update has to open a shell first, which is a strange requirement for a tool whose
job is to stay out of the way.

The engine already does not care who calls it — the TUI is a thin layer over
`State`, `read_installed`, `fetch_feed`, `sign_in`, `install_zip` and
`main(["run", ...])`. A second front-end is therefore a new module, not a
refactor, and adding one costs the engine nothing.

This change adds that front-end at full parity: everything the TUI can do, a
window can do, without a terminal.

## What Changes

- A desktop GUI front-end that launches without a console and presents the
  current state: installed version, newest known version, pending install,
  whether MorningDAW is running, the signed-in account, and the last error.
- Every action reachable by clicking: refresh/check (with release notes),
  update, sign in (including a second-factor code), rollback to a kept installer,
  install from a chosen zip, register or remove the daily task, and quit.
- Long operations run without freezing the window, and their outcome is reported
  in the same words the TUI and the exit codes use.
- Errors that the engine raises are shown as dialogs with the message a person
  can act on, never a Python traceback.
- Credentials are collected in the window (email, password, second factor) and
  still land in Windows Credential Manager through the existing engine helpers —
  the GUI must not create its own credential path.
- The daily task keeps working unchanged; a GUI that is open and a scheduled run
  that fires at the same time must not corrupt `state.json`.
- The TUI keeps working unchanged and remains the keyboard path.
- **Not** included: a tray icon or background mode (the separate
  failure-notification change owns "tell me when it breaks"), installers or
  packaging for other machines, theming, or non-Windows UI polish.

## Capabilities

### New Capabilities

- `gui-frontend`: the desktop window as a front-end to the existing updater
  engine — what it must show, which actions it must offer at parity with the
  console, how it reports progress and failure, and the rules it shares with
  every other front-end (no private credential handling, no behaviour the
  engine does not have).

### Modified Capabilities

<!-- none: openspec/specs is still empty; run-health from
     add-failure-notification is planned but not archived -->

## Impact

- New module `morningdaw_gui.py`, plus a `gui` subcommand in `build_parser` so
  `uv run --script morningdaw_update.py gui` works like `tui`.
- `morningdaw_update.py`: the `gui` dispatch only. No engine behaviour changes;
  the second-factor path already exposes the challenge through `Needs2FA`, and
  `store_credentials` / `stored_email` already exist for the credential dialog.
- Assumed for design review: a desktop window built with Python's bundled
  Tkinter, so no new runtime dependency. If a richer shell is wanted
  (`pywebview`/WebView2 or Qt), that is a different dependency decision and
  should be argued in review rather than assumed here.
- Concurrency: a GUI run and the scheduled task can both write `state.json`.
  Writes are already atomic per file, but read-modify-write is not serialised;
  the GUI's behaviour here is part of the design, not left to luck.
- `README.md` gains a short "Using the window" section next to the TUI one.
