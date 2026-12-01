# Platforms

The engine imports a single `PLATFORM` object and calls it for the handful of
things that differ between operating systems. Everything else — auth, library
parsing, download, sha256 verification, health, exit codes, TUI, GUI — is shared.

`PLATFORM_KEY` comes from `sys.platform` and uses the library's vocabulary:
`windows`, `linux`, `macos`.

## The interface

| Method | Windows | Linux | macOS |
| --- | --- | --- | --- |
| `read_installed()` | registry uninstall key | ask `~/Applications/MorningDAW/app/morningdaw --version` | not implemented |
| `is_running()` | `tasklist` | `pgrep -x morningdaw` | not implemented |
| `apply_payload(work, timeout)` | run the Inno Setup exe, status decides | unpack the `.tar.xz`, replace the directory, symlink the binary | not implemented |
| `register_schedule(at)` | Scheduled Task, elevated | systemd **user** timer | not implemented |
| `remove_schedule()` | delete the task | disable and delete the units | not implemented |
| `notify(title, message)` | Event Log + `NotifyIcon` toast | `notify-send`, log fallback | log only |
| `state_dir` | `%LOCALAPPDATA%\morningdaw-update` | `$XDG_STATE_HOME/morningdaw-update` | `~/Library/Application Support/morningdaw-update` |

Anything not implemented raises `UpdaterError`, which surfaces as exit `30` with
a message naming the platform. Nothing falls back to another platform's build.

## Status

- **Windows** — reference implementation, verified end to end (install, elevation
  refusal, scheduling, notifications).
- **Linux** — verified end to end on Ubuntu (WSL) against the real 1.8.1 payload:
  `login` (Secret Service via `dbus-run-session`), download, checksum, install to
  `~/Applications/MorningDAW`, `--version` detection, `run` exiting `10`, health
  healthy, plus the unhealthy path (exit `30`, notification attempted) and the
  systemd user timer. `notify-send` is absent in WSL and degrades to the log;
  a desktop distribution has it.
- **macOS** — deliberately absent. The payload is a `.pkg` needing root and
  `os-version min="12.0"`; see `openspec/changes/support-macos-and-linux/design.md`
  for the deferred decision and the two no-Apple-key paths.

## Adding a platform

1. Subclass `Platform`, implement the table above, map its `sys.platform` in
   `platform_key()` and its library name in `PLATFORM_ALIASES`.
2. Do not add `sys.platform` checks anywhere else.
3. Verify on the real OS: `login`, `check`, `run`, then `schedule` and a forced
   failure to see the notification.