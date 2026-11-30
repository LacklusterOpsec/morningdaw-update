# Proposal

## Why

The 2026-11-30 fire drill proved the install path works when everything is
allowed — and showed that nothing checks whether it actually ran.

Three holes, all in the same place:

- The elevated path launches with `ShellExecuteW` and only rejects a return code
  `<= 32`. **A declined UAC prompt returns `1223`** (`ERROR_CANCELLED`), so
  clicking No on the elevation prompt is treated as success.
- The already-elevated path calls the installer with `check=False` and never
  looks at its exit status.
- `install_zip` then reads the registry, writes `installed_version` from
  whatever it finds, and returns `EXIT_UPDATED` regardless.

Net effect: refuse the UAC prompt and the updater reports a successful install,
marks the state clean, and clears the failure counters. That is the same class of
silent lie as the wrapper bug — the tool says it did something it did not do —
and it is worse than a crash, because nothing will ever retry.

## What Changes

- The installer's exit status becomes authoritative. Non-zero — including Inno
  Setup's "user cancelled" — is a failure.
- A refused elevation is detected and reported as a failure, with the exit code
  the caller already understands (`EXIT_ERROR`).
- The updater waits for the installer process to finish before concluding
  anything, instead of the current version-equality shortcut that returns
  immediately when the installed version already equals the target.
- Recorded install state (`installed_version`, `installed_build`,
  `installed_location`, `pending_version`) is only updated after a successful
  installer run. A failed or refused run leaves it untouched, so the next run
  tries again instead of believing it is done.
- **Not** included: retry loops, rollback-on-failure, verifying the installed
  binary's signature after the fact, or changing what gets installed. This is
  about reporting truthfully, not about new recovery features.

## Capabilities

### New Capabilities

- `install-execution`: running the vendor installer and deciding whether it
  worked — the exit-status contract, what a refusal or cancellation means, when
  the recorded state may be updated, and what the caller is told.

### Modified Capabilities

<!-- none: run-health describes notification behaviour and is unaffected -->

## Impact

- `morningdaw_update.py`: `install_zip`, `_run_elevated`, `_wait_for_version`
  and the installer invocation shared by the elevated and already-elevated paths.
  Elevation moves from a bare `ShellExecuteW` call to `Start-Process -Verb RunAs
  -Wait -PassThru`, which yields a real exit code and fails loudly when the prompt
  is dismissed.
- `README.md`: the safety section gains one line about a refused elevation being
  a reported failure.
- `tests/test_offline.py`: exit-status handling becomes testable by injecting the
  installer runner, no Windows needed.
- Behaviour change visible to callers: a refused or failed install now exits `30`
  instead of `10`, and does not record an installed version.