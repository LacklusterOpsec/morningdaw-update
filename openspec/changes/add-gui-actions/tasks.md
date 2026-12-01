# Tasks

## 1. Engine seams

- [x] 1.1 `sign_in` accepts a `twofa` provider and only falls back to the stdin prompt when none is given; verify with unit tests for provider-supplied, explicit no-prompt, and interactive cases
- [x] 1.2 Extract `run_update(state, *, force, dry_run, interactive, no_notify, twofa, progress)` from `cmd_run` and make `cmd_run` a thin wrapper; verify the existing cmd_run tests still pass unchanged and that `run --dry-run` still exits 10
- [x] 1.3 `download_installer` reports `(received, total)` per chunk when given a progress callback; verify with a fake response object that the callback sees increasing bytes and a final total

## 2. Window actions

- [x] 2.1 Add the action row (Update now, Sign in, Rollback, Install file…, Changelog, Refresh, Close) plus a progress bar that only appears while working, and disable all actions together; verify by starting each action and watching the states
- [x] 2.2 Update now: run `run_update` on a worker with the GUI's 2FA and progress providers, report the outcome in the window, and refresh the badge; verify against a real run that is already current, and one that fails (no network)
- [x] 2.3 2FA dialog: `simpledialog` on the UI thread, worker blocked on an event with a timeout, empty answer treated as failure; verify by simulating a `Needs2FA` sign-in and by dismissing the dialog
- [x] 2.4 Sign in: a dialog with email, password and optional code, passed to `login`/`store_credentials`; verify a successful sign-in updates the account line and a wrong password reports the failure without storing anything
- [x] 2.5 Rollback: list kept installers newest first, confirm, then `install_zip(force=True)`; verify with two kept installers and with none
- [x] 2.6 Install file…: file picker, `verify_zip`, confirm, `install_zip`; verify a real zip installs and a non-zip is refused

## 3. Verification and docs

- [x] 3.1 Replace the read-only grep test with "the window never writes state or credentials itself" and assert the engine calls it is allowed to make; verify it fails if `State.save` is added
- [x] 3.2 Update the README window section: it can now update, sign in, roll back and install a file; note the UAC prompt appears over the window
- [ ] 3.3 Walk the whole thing on this machine: open, update (already current), roll back to the kept 1.8.1, then check the badge and status agree

## Workflow follow-up

- Verify with `openspec verify`, then archive so the modified `gui-frontend`
  requirement and the four new ones reach main specs.