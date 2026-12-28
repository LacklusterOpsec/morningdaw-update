# Changelog

Notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.2] - 2026-12-27

### Fixed

- The fallback installer filename now uses the platform label (`Linux`, `macOS`)
  instead of always `Windows`.
- A failed download removes its `.part` file instead of leaving it behind.
- Manual `install` and `rollback` record their outcome, so they clear a deferral
  or failure streak like a scheduled run does.
- `verify_zip` only treats `.sha256`/`.sha256sum` files, checksum-named files,
  or lines that pair a hash with a file in the archive as checksums; a hash
  mentioned in a README no longer refuses the install.
- Launching `morningdaw_gui.py` directly now configures logging.

## [0.1.1] - 2026-12-26

### Fixed

- The README screenshot and documentation links now use absolute GitHub URLs,
  so they render in the PyPI project description instead of breaking as
  relative paths. The desktop window is no longer described as read-only.
- The version check selects the feed entry for the running platform rather than
  always the Windows one.
- A failed Linux payload swap restores the previous install instead of deleting
  both copies.
- Unexpected errors are recorded as `EXIT_ERROR` with state, counters and a
  notification, rather than escaping as a traceback.
- The TUI asks for a 2FA code in a Textual dialog and no longer stacks logging
  handlers on each update.
- A failed notification is no longer recorded as delivered.
- A run skips installing when the account's library is not newer than the
  installed build; unsupported platforms name themselves in refusals.
- `uv.lock` is synced to the project version.

## [0.1.0] - 2026-12-06

First public release.

### Added

- Commands `check`, `login`, `run`, `install`, `rollback`, `status`, `schedule`,
  `tui` and `gui`, with exit codes `0` up to date, `10` installed, `20` deferred,
  `30` error and `40` needs a 2FA code.
- The update pipeline: anonymous product feed, authenticated library download,
  archive integrity plus vendor `.sha256` verification, then a silent Inno Setup
  install.
- Credentials held in the OS keychain only — Windows Credential Manager or
  Secret Service on Linux — and sent only to the Morningdew endpoint.
- Windows support: registry version detection, running-process check, an
  elevated Scheduled Task with a daily and a logon trigger, Event Log entries
  and toast notifications.
- Linux support: portable directory install into `~/Applications/MorningDAW`
  with a `~/.local/bin/morningdaw` symlink, a systemd user timer, and
  `notify-send` notifications.
- Health reporting: failures, 2FA-stuck logins, repeated deferrals and stale
  runs raise one notification per incident, governed by
  `MORNINGDAW_REMIND_DAYS`, `MORNINGDAW_STALE_DAYS` and `MORNINGDAW_NO_NOTIFY`.
- A read-only Tkinter window and a Textual TUI, both front-ends over the same
  engine and the same exit codes.
- Rollback to the newest kept installer or to a named version; the last three
  installers are kept.
- An offline test suite and a CI matrix on `windows-latest` and `ubuntu-latest`,
  including a Linux platform-selection job.
- Published to PyPI as `morningdaw-update`, installable with
  `uv tool install morningdaw-update`.

### Security

- Every archive is checked with `zipfile.testzip()` and, when the vendor ships
  one, against its `.sha256` before anything is installed.
- Nothing is installed while `MorningDaw.exe` is running; a refused elevation or
  a failed installer leaves the update pending rather than recording success.
- The project ships under the MIT licence.

[0.1.2]: https://github.com/LacklusterOpsec/morningdaw-update/releases/tag/v0.1.2
[0.1.1]: https://github.com/LacklusterOpsec/morningdaw-update/releases/tag/v0.1.1
[0.1.0]: https://github.com/LacklusterOpsec/morningdaw-update/releases/tag/v0.1.0
