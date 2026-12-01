# Tasks

## 1. The window

- [x] 1.1 Add `morningdaw_gui.py` with `status_lines(state, installed, running, health)` returning the labelled facts, and a `UpdaterWindow(tk.Tk)` that renders them; verify the strings contain installed/newest versions, account and health verdict with a plain unit test
- [x] 1.2 Lay out the window: status block, button row (Check, Changelog, Refresh, Quit), scrolling log pane; verify by opening it once and confirming every field and button is visible at the default size
- [x] 1.3 Refresh state on a 5 s timer and on demand, reusing `status_lines`; verify that editing `state.json` by hand changes the window without a relaunch

## 2. Background work

- [x] 2.1 Run the feed check on a worker thread, marshalling the result back with `after(0, ...)`, with a busy flag that disables the button while in flight; verify the window stays responsive during a check and reports "up to date" and "update available" correctly
- [x] 2.2 Show release notes for the newest build in the log pane; verify the notes appear without blocking and match `run --notes` output
- [x] 2.3 Report failures in the window instead of raising: offline feed, malformed response, and an unexpected exception all produce a readable line; verify by pointing the feed at an invalid host in a test and by a deliberately raised exception

## 3. Single instance and entry point

- [x] 3.1 Guard with a session-local named mutex and exit with a message when a window already exists; verify by launching twice and confirming only one window and the message
- [x] 3.2 Add the `gui` subcommand with `--selftest`, which builds the window, refreshes once, prints the facts and exits 0; verify with `uv run --script morningdaw_update.py gui --selftest`
- [x] 3.3 Assert the read-only contract in a test: the GUI module's source must not call `State.save`, `sign_in`, `download_installer` or `install_zip`; verify the test fails if one is added

## 4. Documentation

- [x] 4.1 Add "Using the window" to the README: how to launch it, what it shows, that it cannot install yet, and that a console window stays attached; verify the documented command works as written

## Workflow follow-up

- Ask for review, run the verify workflow, then archive so `gui-frontend` joins the main specs.