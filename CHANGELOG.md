# Changelog

Notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.1] - 2026-12-26

### Fixed

- The README screenshot now uses an absolute raw GitHub URL, so it renders in
  the PyPI project description instead of breaking as a relative path.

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

[0.1.1]: https://github.com/LacklusterOpsec/morningdaw-update/releases/tag/v0.1.1
[0.1.0]: https://github.com/LacklusterOpsec/morningdaw-update/releases/tag/v0.1.0
