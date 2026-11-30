# Design

## Context

See `proposal.md` — Why. Current mechanics in `install_zip`:

- The zip is extracted to a temp directory and the payload `.exe` is picked by
  `find_installer` (unambiguous: the archive contains one exe and its `.sha256`).
- Already privileged (`is_admin()`): `subprocess.run([...], check=False)` and the
  return value is dropped.
- Not privileged: `ShellExecuteW(..., "runas", ...)`, then `_wait_for_version`,
  which returns immediately when the expected version already equals the
  installed one — i.e. on every reinstall.
- Either way, state is then read back from the registry and marked installed.

The scheduled task runs with `RunLevel Highest`, so the automatic path is always
the "already privileged" branch; the elevation branch is what a human triggers
from a normal shell.

## Goals / Non-Goals

**Goals:**

- One place that knows how to run the installer and obtain its exit status.
- Elevation refusal and installer failure indistinguishable from success only if
  they in fact succeeded.
- Testable offline by injecting the runner, with no Windows and no installer.

**Non-Goals:**

- Retrying, rolling back, or repairing a failed install.
- Killing the installer on timeout (the wrapper is killed; the installer may
  survive, and that is reported honestly rather than hidden).
- Changing what the installer is asked to do (`/VERYSILENT /SUPPRESSMSGBOXES
  /NORESTART /CLOSEAPPLICATIONS /SP-` stays as is).

## Decisions

**1. Elevation via `Start-Process -Verb RunAs -Wait -PassThru`, not
`ShellExecuteW`.**
Only the process object has the exit code, and only `Start-Process` gives one
for an elevated child; `ShellExecuteW` returns a launch status whose success
range (`> 32`) includes `1223 ERROR_CANCELLED`. `-Wait` also removes the need for
version polling, because it returns when the installer really exits.
*Alternatives:* `ShellExecuteW` plus polling `Get-Process` by name (fragile: the
process name is the installer's, which can be reused; exit codes unobtainable);
`CreateProcess` with `runas` (requires the shell API anyway).

**2. PowerShell returns JSON, Python decides.**
The wrapper prints `{"ok": true, "code": N}` or
`{"ok": false, "error": "..."}`; Python parses it. This keeps the UAC dismissal
(`Start-Process` throws "The operation was canceled by the user") separate from a
legitimate non-zero installer status, which needs different wording.
*Alternatives:* `$p.ExitCode` as a bare number with a sentinel for errors (loses
the reason); deciding in PowerShell (splits the policy across two languages).

**3. Exit status is mapped to a message where it is known.**
Inno Setup's documented statuses (1 cancelled, 2 fatal, 3 unsupported Windows,
4 insufficient privileges, 5 insufficient space) become a short reason in the
error, with the raw number kept for anything else.

**4. State is written only after a zero exit.**
`installed_version` / `installed_build` / `installed_location` are refreshed from
the registry only on success, and `pending_version` is cleared only then. On
failure the exception propagates to the existing `UpdaterError` handling, which
already produces `EXIT_ERROR` and leaves `pending_version` alone.

**5. The timeout still exists, but reports rather than waits.**
`INSTALL_TIMEOUT` bounds the wrapper call. On expiry the run fails with "installer
did not finish within Ns"; the installer itself is not killed, because killing a
half-finished Inno install is worse than leaving it.

## Risks / Trade-offs

- **`-Wait` blocks the calling process for the whole install** (tens of seconds).
  Acceptable: the only callers are the CLI, the scheduled task and the TUI worker
  thread.
- **Timeout leaves an installer running** that may install later, so a subsequent
  run can find a version it did not record → the next `run` re-reads the registry
  and self-corrects; the notification for the failed run is accurate at the time
  it fires.
- **PowerShell availability** is assumed everywhere else in this tool already
  (event log, toast), so it adds no new dependency.
- **A user who declines UAC now gets an error instead of a false "installed"** —
  mildly noisier, deliberately.

## Migration Plan

None. Behaviour changes only in the failure direction; a successful install
behaves exactly as before.

## Open Questions

None.