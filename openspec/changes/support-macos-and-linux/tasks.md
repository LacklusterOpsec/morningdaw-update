# Tasks

## 1. Phase A — the seam

- [ ] 1.1 Define the platform interface (`installed_version`, `is_running`, `install`, `schedule`, `unschedule`, `notify`, `state_dir`, `platform_key`) and a `current_platform()` resolver that refuses unknown platforms; verify with a fake platform injected into the engine
- [ ] 1.2 Move the Windows implementation behind the interface with no behaviour change; verify the existing 21-test suite and a live `status`/`run --dry-run` before and after
- [ ] 1.3 Replace `windows_library_entry` with a selector driven by `platform_key()`; verify on this machine that Windows still picks the Windows entry, and with a faked Linux platform that it picks the Linux one
- [ ] 1.4 Make `state_dir()` per-platform (LOCALAPPDATA / XDG_STATE_HOME / Application Support) with a one-time note in the README; verify the Windows path is unchanged and a dry run on a faked platform writes to the faked path
- [ ] 1.5 Document the interface in `docs/platforms.md`; verify every method named there exists on the Windows implementation

## 2. Phase B — Linux

- [ ] 2.1 Implement Linux `installed_version` by running `morningdaw --version` with a timeout, returning unknown when it cannot be parsed; verify against the real 1.8.1 tarball unpacked in a temp prefix
- [ ] 2.2 Implement Linux `install`: verify sha256, unpack the outer zip, unpack the inner `tar.xz`, replace the target directory without leaving a half-replaced copy, symlink the binary; verify by installing into a temp prefix and confirming `morningdaw --version` afterwards
- [ ] 2.3 Implement Linux `is_running` with `pgrep`; verify while a dummy process named `morningdaw` is and is not running
- [ ] 2.4 Implement `schedule`/`unschedule` as a systemd user timer and service; verify `systemctl --user list-timers` shows the trigger and that removing it leaves nothing behind
- [ ] 2.5 Implement Linux `notify` with `notify-send`, falling back to the log when it fails or no session bus exists; verify a message arrives and that the fallback writes the log line
- [ ] 2.6 Run the whole cycle in a clean Linux VM: `login`, `check`, `run`, verify the install, confirm the health verdict and exit codes; record what differed from Windows in `docs/platforms.md`
- [ ] 2.7 Add a CI job that runs the offline suite on Linux; verify it passes with the platform fakes

## 3. Phase C — macOS

- [ ] 3.1 Resolve the elevation question in `design.md` with a decision, then implement macOS `install` accordingly (package signature check, sha256, `installer -pkg`); verify a real install succeeds and a declined elevation is reported as a failure
- [ ] 3.2 Implement macOS `installed_version` from the installed app's `Info.plist`; verify it matches the build that was installed
- [ ] 3.3 Implement macOS `is_running` with `pgrep`; verify with the app open and closed
- [ ] 3.4 Implement `schedule`/`unschedule` as a LaunchAgent with `StartCalendarInterval`; verify `launchctl print` shows it and removal leaves nothing behind
- [ ] 3.5 Implement macOS `notify` with `osascript`, falling back to the log; verify the notification appears and the fallback logs
- [ ] 3.6 Run the whole cycle on real macOS hardware: `login`, `check`, `run`, verify the install, health verdict and exit codes; record differences in `docs/platforms.md`

## 4. Closing

- [ ] 4.1 Update `README.md` for three platforms: supported matrix, install locations, scheduling commands, and the macOS privilege caveat; verify each documented command on the platform it names
- [ ] 4.2 Run `openspec verify` against this change before archiving it

## Workflow follow-up

- Phase A can be applied and archived on its own; phases B and C each get their
  own review, and phase C should not start before the elevation decision.