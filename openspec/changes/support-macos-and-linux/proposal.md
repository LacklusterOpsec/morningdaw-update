# Proposal

## Why

The updater only works on Windows, but the account it signs in with owns all
three builds. Verified against the live library on 2026-11-30:

| Entry | Version | Payload |
| --- | --- | --- |
| MorningDAW (WIN) | 1.8.1 | `MorningDAW-…-Windows-x64.exe` (Inno Setup) |
| MorningDAW (MAC) | 1.8.1 | `MorningDAW-…-macOS-universal.pkg` |
| MorningDAW (Linux) | 1.8.1 | `…-Linux-x86_64.tar.xz` → a portable `app/` directory |

Today `windows_library_entry()` picks whichever entry looks like Windows and
nothing checks the platform, so on a Mac or a Linux box the tool would download
the wrong payload and then fail confusingly — or worse, install nothing and
report success after a deferral it should not have made.

Most of the machinery is already platform-neutral: the PHP API, the download and
sha256 verification, the state model, the health/notification policy, the CLI,
the Textual TUI, the Tkinter window, and `keyring` (Credential Manager, Keychain
and Secret Service all supported). What is Windows-specific is eight narrow
seams, not the architecture.

## What Changes

- A platform seam: installed-version detection, "is the DAW running", install,
  scheduling, notification delivery and state/log paths become per-platform
  implementations behind one small interface. The engine stops calling `winreg`,
  `tasklist`, `schtasks` and PowerShell directly.
- The library entry is selected by the platform the tool is running on, and the
  tool refuses clearly when the account has no build for it.
- Linux: install by unpacking the portable directory (user-local, no root),
  schedule with a systemd user timer, notify with `notify-send` falling back to
  the log.
- macOS: **deferred.** The payload shape and the free (no-Apple-key) elevation
  options are recorded in `design.md`; no macOS phase will be applied for now.
  There is no Mac here to verify against, and a notarized helper would need a paid
  Apple Developer membership this project is not buying.
- Windows behaviour is unchanged; the current code becomes the reference
  implementation behind the seam.
- Docs and CI gain a platform matrix.
- **Not** included: a macOS phase (deferred), a tray app, signed/notarized builds
  of this tool, or changing what the Windows path does.

## Capabilities

### New Capabilities

- `platform-support`: how the updater behaves on a platform other than Windows —
  which library entry it may use, how it finds the installed version, how it
  applies each payload shape, how unattended runs are scheduled, and how it
  reports failure there.

### Modified Capabilities

<!-- none: run-health and install-execution are unaffected in behaviour; they
     gain per-platform delivery and payload handling, which the new capability
     covers -->

## Impact

- New platform module(s); `read_installed`, `is_running`, `install_zip`,
  `_installer_status`, `cmd_schedule`, `notify`, `APP_DIR` and the GUI's mutex
  become platform-dispatched.
- `windows_library_entry` is replaced by a platform-aware selector.
- State and log locations follow each platform's convention, so a user moving
  machines does not collide with a Windows path.
- Tests: the OS-specific functions become injectable, so the suite stays one
  runner while gaining per-platform fakes; a CI matrix is a separate task.
- Effort is estimated in `design.md`; the short version is ~10–15 focused days,
  with macOS carrying most of the risk.