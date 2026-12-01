# Tasks

## 1. Phase A — the seam

- [x] 1.1 Define the platform interface (`installed_version`, `is_running`, `install`, `schedule`, `unschedule`, `notify`, `state_dir`, `platform_key`) and a `current_platform()` resolver that refuses unknown platforms; verify with a fake platform injected into the engine
- [x] 1.2 Move the Windows implementation behind the interface with no behaviour change; verify the existing 21-test suite and a live `status`/`run --dry-run` before and after
- [x] 1.3 Replace `windows_library_entry` with a selector driven by `platform_key()`; verify on this machine that Windows still picks the Windows entry, and with a faked Linux platform that it picks the Linux one
- [x] 1.4 Make `state_dir()` per-platform (LOCALAPPDATA / XDG_STATE_HOME / Application Support) with a one-time note in the README; verify the Windows path is unchanged and a dry run on a faked platform writes to the faked path
- [x] 1.5 Document the interface in `docs/platforms.md`; verify every method named there exists on the Windows implementation

## 2. Phase B — Linux

- [x] 2.1 Implement Linux `installed_version` by running `morningdaw --version` with a timeout, returning unknown when it cannot be parsed; verify against the real 1.8.1 tarball unpacked in a temp prefix
- [x] 2.2 Implement Linux `install`: verify sha256, unpack the outer zip, unpack the inner `tar.xz`, replace the target directory without leaving a half-replaced copy, symlink the binary; verify by installing into a temp prefix and confirming `morningdaw --version` afterwards
- [x] 2.3 Implement Linux `is_running` with `pgrep`; verify while a dummy process named `morningdaw` is and is not running
- [x] 2.4 Implement `schedule`/`unschedule` as a systemd user timer and service; verify `systemctl --user list-timers` shows the trigger and that removing it leaves nothing behind
- [x] 2.5 Implement Linux `notify` with `notify-send`, falling back to the log when it fails or no session bus exists; verify a message arrives and that the fallback writes the log line
- [ ] 2.6 Run the whole cycle in a clean Linux VM: `login`, `check`, `run`, verify the install, confirm the health verdict and exit codes; record what differed from Windows in `docs/platforms.md`
- [ ] 2.7 Add a CI job that runs the offline suite on Linux; verify it passes with the platform fakes

## 3. Phase C — macOS (deferred, not tracked)

Not part of this change's tracked work. Kept here so the research is not lost;
see `design.md` → "Deferred decision: macOS".

- Free path 1: a root LaunchDaemon in `/Library/LaunchDaemons`, installed once
  with `sudo`, running the updater as root on a calendar trigger. No signing, no
  Apple membership.
- Free path 2: a `sudoers` rule scoped to `installer -pkg`, with the LaunchAgent
  still running as the user.
- Both need a real Mac to verify; neither is verifiable from Windows.
- `platform_key()` must refuse `darwin` until one of them is implemented and
  tested.

## 4. Closing

- [x] 4.1 Update `README.md` for three platforms: supported matrix, install locations, scheduling commands, and the macOS privilege caveat; verify each documented command on the platform it names
- [ ] 4.2 Run `openspec verify` against this change before archiving it

## Workflow follow-up

- Phase A can be applied and archived on its own; phases B and C each get their
  own review, and phase C should not start before the elevation decision.