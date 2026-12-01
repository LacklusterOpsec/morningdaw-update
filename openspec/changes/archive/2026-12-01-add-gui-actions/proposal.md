# Proposal

## Why

The window can show everything and do nothing. When the badge says unhealthy or
`1.9.0 available`, the only way to act is to open a terminal and remember the
subcommand — the exact friction the window was built to remove. The read-only
shell proved the seam; this is the half that makes it useful.

## What Changes

- **Update now** runs the same pipeline as `run`: check, sign in, download,
  verify, install. The window shows a determinate progress bar during the
  download and the outcome when it finishes.
- **Sign in** collects email, password and a second-factor code in a dialog,
  hands them to the engine, and stores them where the CLI does.
- **Rollback** lists the installers actually kept, newest first, and reinstalls
  the chosen one after a confirmation.
- **Install file…** takes a zip you already have, verifies it, and installs it.
- A 2FA challenge during an update opens a dialog instead of trying to read
  stdin, and the run continues with the code.
- Actions are performed by calling the engine. The window gains no auth logic, no
  download logic and no state writing of its own.
- **Not** included: registering or removing the daily task from the window (it
  needs elevation and belongs with the scheduler story), cancel buttons for a
  running install, and tray/background behaviour.

## Capabilities

### New Capabilities

<!-- none -->

### Modified Capabilities

- `gui-frontend`: the read-only requirement is replaced by "actions go through the
  engine", and four ADDED requirements describe update, sign-in, rollback and
  install-from-file, including progress and the 2FA dialog.

## Impact

- `morningdaw_update.py`: `sign_in` takes an optional second-factor provider
  instead of only prompting on stdin; `cmd_run`'s body becomes a callable the GUI
  can invoke with its own providers; `download_installer` reports progress.
- `morningdaw_gui.py`: an action bar, a progress bar, a sign-in dialog, a rollback
  chooser, a file picker, and the thread/queue plumbing for all of it.
- Tests: the prompt seam and progress callback are unit-tested with fakes; the
  existing read-only guard test is replaced by "no state writes, no private
  I/O" assertions.
- Elevation is unchanged: an install from the window still raises the normal UAC
  prompt, which will appear over the window.