# Proposal

## Why

The updater can only be driven from a console: you need to know the subcommand
vocabulary, remember which key does what in the Textual app, and the interface
dies when the terminal does. Someone who wants to glance at status has to open a
shell first, which is a strange requirement for a tool whose job is to stay out
of the way.

The engine already does not care who calls it — the TUI is a thin layer over
`State`, `read_installed`, `fetch_feed`, `latest_release` and `assess_health`. A
second front-end is a new module, not a refactor.

## What Changes

This change is deliberately the **read-only shell**: a window that opens, shows
what is going on, and can ask the feed whether there is something new. It cannot
install anything.

- A desktop window launched by a `gui` subcommand, no terminal needed to look at
  it.
- Shows: installed version, newest known version, pending install, whether
  MorningDAW is running, the signed-in account, the health verdict and the last
  successful run — the same facts `status` prints.
- **Check now** queries the product feed and reports whether a newer build
  exists, without blocking the window.
- **Changelog** shows the release notes for the newest build in the window.
- **Refresh** re-reads local state; the window also refreshes itself on a timer.
- Failures (no network, bad response) are shown in the window, never as a
  traceback and never as a silent nothing.
- One window at a time per user session; a second launch says it is already
  running and exits.
- **Not** included, deliberately: update, install, rollback, sign-in, 2FA, task
  registration, tray mode. Those need the prompt seam and elevation work that
  belong in a follow-up change (`add-gui-actions`), and nothing here blocks them.

## Capabilities

### New Capabilities

- `gui-frontend`: the desktop window as a read-only front-end to the existing
  updater engine — what it must display, which read-only actions it offers, how
  it reports progress and failure, and the rule that it shares the engine's state
  and credentials rather than keeping its own.

### Modified Capabilities

<!-- none: run-health and install-execution are unaffected -->

## Impact

- New module `morningdaw_gui.py` and a `gui` subcommand in `build_parser`.
- No engine behaviour changes: the window calls `State.load`, `read_installed`,
  `is_running`, `assess_health`, `fetch_feed` and `latest_release`.
- Built with Python's bundled Tkinter, so no new runtime dependency. A richer
  shell (WebView2, Qt) remains a later decision, not part of this.
- `README.md` gains a "Using the window" section next to the TUI one.
- The window never writes `state.json`, so it cannot race the scheduled task.