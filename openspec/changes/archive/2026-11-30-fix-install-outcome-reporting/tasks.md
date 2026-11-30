# Tasks

## 1. One installer runner

- [x] 1.1 Add `_run_installer(installer, params, timeout)` that returns the installer's exit status: `subprocess.run` when already privileged, `Start-Process -Verb RunAs -Wait -PassThru` returning JSON when not, raising `UpdaterError` on timeout or unparseable output; verify by unit test with a injected `subprocess.run` returning a fake process result
- [x] 1.2 Map known Inno Setup statuses (1 cancelled, 2 fatal, 3 unsupported Windows, 4 privileges, 5 disk space) to a short reason and raise `UpdaterError` on any non-zero status; verify with unit tests for 0, 1 and an unknown code
- [x] 1.3 Report a refused elevation distinctly: `{"ok": false, "error": ...}` becomes "elevation was refused or failed: <reason>"; verify by feeding the parser the JSON PowerShell emits for a dismissed prompt

## 2. Wire it into the install

- [x] 2.1 Replace the `ShellExecuteW` + `_wait_for_version` pair in `install_zip` with `_run_installer`, and check the status in the privileged branch that currently passes `check=False`; verify the reinstall case waits for the process by asserting `_run_installer` is called before any state write
- [x] 2.2 Only refresh `installed_version` / `installed_build` / `installed_location` and clear `pending_version` after a zero status, so a failure leaves them untouched; verify with a unit test that a forced non-zero status leaves a stale `installed_version` and the pending version in place
- [x] 2.3 Confirm the failure surfaces as `EXIT_ERROR` through both entry points (`install` and `run`); verify with a test that `main(["install", "--zip", ...])` returns `30` when the runner reports a cancelled setup

## 3. Documentation

- [x] 3.1 Add one line to the README safety section: a refused elevation or a failed installer is reported as a failure and the update stays pending; verify the wording matches the exit code behaviour in the test from 2.3

## Workflow follow-up

- Ask for review, then archive so `install-execution` joins the main specs.