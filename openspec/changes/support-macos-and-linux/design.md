# Design

## Context

See `proposal.md` — Why. What the payloads actually are (pulled from the live
library on 2026-11-30) shapes every decision below:

| Platform | Outer | Inner | Notes |
| --- | --- | --- | --- |
| Windows | 29 MB zip | `…-Windows-x64.exe` + `.sha256` | Inno Setup; installed today |
| Linux | 35 MB zip | `…-Linux-x86_64.tar.xz` (35 MB) | tar contains `MorningDAW-<ver>-Linux-x86_64/app/` with a 73 MB `morningdaw` binary, `libmp3lame.so.0`, `assets/`, `uninstall.sh`. No `.desktop`, no AppImage, **no build-info or version file anywhere in 720 entries** |
| macOS | 70 MB zip | `…-macOS-universal.pkg` (69.7 MB) + `.sha256` | Product archive → one component package; `Distribution` declares **`os-version min="12.0"`** and `hostArchitectures="arm64,x86_64"`; installs `Applications/MorningDaw.app` (`com.morningdaw.app`, 160 MB installed). `__MACOSX/._*` litter to ignore |

## Goals / Non-Goals

**Goals:**

- The engine contains zero platform API calls; it asks a seam.
- Windows keeps byte-for-byte behaviour; it becomes the reference implementation.
- Adding the third platform is additive, not another refactor.

**Non-Goals:**

- Cross-compiling this tool, or shipping installers for it.
- A tray app on any platform.
- Solving macOS privilege escalation by assumption — see Open Questions.

## Decisions

**1. One interface, three implementations, chosen by `sys.platform`.**
The seam is deliberately small, because these are the only things that differ:

```
installed_version() -> str | None     # registry / Info.plist / binary or recorded
is_running()        -> bool           # tasklist / pgrep
install(zip)        -> int            # Inno / tar extract / pkg installer
schedule(time)      -> None           # schtasks / systemd --user / launchd
unschedule()        -> None
notify(title, msg)  -> None           # EventLog+toast / notify-send / osascript
state_dir()         -> Path           # LOCALAPPDATA / XDG / Application Support
platform_key()      -> str            # "windows" | "linux" | "macos"
```

Everything else — auth, library parsing, download, sha256, health, exit codes,
TUI, GUI — stays shared. The interface is a module-level object the engine
imports, so tests can substitute a fake platform without touching the OS.

*Alternatives:* `if sys.platform` sprinkled through the engine (the current
state, and the reason this proposal exists); a plugin system with entry points
(too much machinery for three implementations).

**2. Platform keys match the library's vocabulary.**
The library entries are `windows`, `linux`, `mac`; `sys.platform` gives
`win32`, `linux`, `darwin`. One mapping table, one place to be wrong, and the
selector refuses rather than defaulting.

**3. Linux installs user-local by default.**
`~/Applications/MorningDAW/app` with a `~/.local/bin/morningdaw` symlink, because
the payload is a plain directory and the vendor ships `uninstall.sh`. No root, so
the systemd **user** timer can do the whole job unattended. A `--prefix` flag can
add `/opt` later for people who want it; that is out of scope now.

**4. macOS installs with `installer -pkg -target /`.**
That is the only supported way to apply a `.pkg`, and it needs root (see Open
Questions). Before installing, verify the package signature (`pkgutil
--check-signature`) and the sha256 we already check, and strip `__MACOSX` entries
when unpacking so the litter does not confuse `find`.

**5. Linux version detection reads the binary, not the directory.**
There is no version file in the payload, so `morningdaw --version` (allow a
short timeout, parse the first version-looking token) is the only honest source;
if that fails, report unknown rather than assuming. The recorded install path in
`state.json` stays the authority for *where*, not *what version*.

**6. Scheduling: systemd user timer first, cron never.**
A `.timer` + `.service` pair in `~/.config/systemd/user` gives `OnCalendar`,
logging to journald, and no root. `cron` is not dependable for GUI-session
notification and adds a second code path for no benefit. macOS uses a
LaunchAgent with `StartCalendarInterval`.

**7. Notification parity is about the message, not the mechanism.**
Windows writes the Event Log and a toast; Linux uses `notify-send` with the log
as fallback; macOS uses `osascript display notification`. The health model,
dedup and reminder policy are untouched, so `run-health` stays valid.

**8. Phasing, each phase its own apply.**
(a) seam + platform selection, Windows behind it, no behaviour change; (b) Linux
end to end; (c) macOS end to end. Each phase ships something verifiable.

## Effort estimate

One developer who knows this codebase, excluding the macOS privilege decision:

| Workstream | Days |
| --- | --- |
| Seam + selection, Windows moved behind it, tests | 1–1.5 |
| Linux: detect, install, systemd timer, notify, tests | 2–3 |
| macOS: detect, pkg install, LaunchAgent, notify, signature check | 3–4 |
| GUI/TUI portability (mutex, DPI, fonts) | 0.5–1 |
| CI matrix for three runners + docs | 1–2 |
| Real hardware verification (Linux VM easy; a Mac is unavoidable) | 2–4 |
| **Total** | **≈10–15** |

macOS is the riskiest third and the one that cannot be verified on this machine.

## Risks / Trade-offs

- **macOS `.pkg` needs root** → the whole unattended story depends on the open
  question below; without an answer this platform may ship as "prompts for admin"
  rather than "unattended", which is a different product claim.
- **No Linux version metadata** → detection depends on the binary's `--version`
  output, which the vendor never promised to keep stable.
- **Payload layout can change** (the Linux zip name already carries `_sha`) → the
  install step must fail loudly on an unexpected shape instead of guessing.
- **Three platforms, one test suite** → OS-specific code must be injectable, or
  the suite becomes Windows-only in practice.
- **Notification differences** (toast vs `notify-send` vs Notification Center)
  mean "the owner was told" is weaker on Linux without a running session bus;
  the log fallback is the safety net.

## Migration Plan

None for Windows users. Phase (a) is a refactor with a green test suite before and
after; if a phase is abandoned, the Windows path is unaffected.

## Deferred decision: macOS

macOS is **not** being built now, and the reason is not technical difficulty —
it is that the return does not justify the setup cost:

- **No paid key is actually required for one machine.** A `.pkg` install needs
  root, and there are two free paths: a root LaunchDaemon installed once with
  `sudo` (runs the daily update as root, no signing involved), or a `sudoers`
  rule for `installer -pkg`. Notarization is only needed to *distribute* a signed
  helper to other machines, which this project has no reason to do. So the $99
  Apple Developer membership is avoidable.
- **What is not avoidable is a Mac running macOS 12 or newer.** The payload
  declares `os-version min="12.0"`, so a Big Sur machine (a 2015 MacBook Air, for
  example) cannot install the app at all — it can host the Python side but cannot
  test install, version detection, `is_running` or launchd. Neither free path can
  be verified from Windows, and an unverifiable install path is exactly the kind
  of thing that silently does the wrong thing — which is the failure mode this
  project exists to remove.
- **Phase B needs none of this.** Linux installs user-local with no elevation at
  all, so it delivers a second platform without touching any of it.

If macOS is ever revisited, start from the free paths above, not from a
privileged helper. Until then the requirement "macOS package" in the spec stays
unimplemented by design, and `platform_key()` must refuse `darwin` rather than
attempt something untested.