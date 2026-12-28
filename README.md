# morningdaw-update

[![PyPI](https://img.shields.io/pypi/v/morningdaw-update.svg)](https://pypi.org/project/morningdaw-update/)

Keeps [MorningDAW](https://edu.morningdewmedia.com/product/morningdaw) up to date
without opening the store, signing in, and clicking download.

The app updates every few days. This script checks the public product feed, and
when there is a new build it signs in to your Morningdew account, downloads the
latest build from your library, and installs it silently — but only when the DAW
is not running.

## What this is

A helper for an account you already own. It signs in with your own credentials,
reads your own library, and installs the build you are entitled to — the same
file the store hands you, checked against the checksum the vendor ships with it.

- **Not a bypass.** No licence check is circumvented, nothing is decrypted or
  redistributed, and no one else's account is involved.
- **Not affiliated with Morningdew Media**, and not endorsed by them. These are
  the endpoints their own client uses; they are undocumented and may change.
- **Nobody needs your password.** Credentials go to the OS keychain on your
  machine, and the tool sends them nowhere else. If someone offers to "help" and
  asks for your password or a session token, that is not this tool.

## How it works

MorningDAW's own store client talks to a small PHP backend. The same endpoints
are reachable without a browser:

| Step | Endpoint | Auth |
| --- | --- | --- |
| Version check | `GET /api/backend/products.php?req=get_products` | none |
| Sign in | `POST /api/backend/login.php` (`req=sign_in`) | none |
| Library | `POST /api/backend/user_library.php` (`req=get_user_downloads`) | `Authorization: <GUID>` |
| Download | `POST /api/backend/user_library.php` (`req=download_software_version`) | form `token=<GUID>` |

The version check is anonymous, so the daily run touches no credentials unless
there is actually something to install. The download is an authenticated POST
that streams a zip — there is no signed URL to expire.

Full details, including the exact form fields, are in [docs/api.md](https://github.com/LacklusterOpsec/morningdaw-update/blob/main/docs/api.md).

## Install

From a clone, with nothing to set up:

```powershell
uv run --script morningdaw_update.py login      # stores credentials in Credential Manager
uv run --script morningdaw_update.py check      # is there a new build?
uv run --script morningdaw_update.py run        # check + download + install
```

`uv` resolves the dependencies from the script header; there is no venv to
manage.

Or install it as a command:

```powershell
uv tool install morningdaw-update
uv tool install git+https://github.com/LacklusterOpsec/morningdaw-update  # latest commit
morningdaw-update check
```

To try it without installing anything:

```powershell
uvx morningdaw-update check
```

The package ships three modules (`morningdaw_update`, `morningdaw_tui`,
`morningdaw_gui`), so `--tui`-style launchers and `import morningdaw_update`
both work after installation.

## Commands

| Command | What it does |
| --- | --- |
| `check` | Compare installed vs. latest. `--json` for scripts, `--notes` for the changelog. |
| `login` | Store email + password in the OS keychain. Run once. |
| `run` | The daily job: check, sign in, download, verify, install. |
| `install` | Install a zip you already downloaded. |
| `rollback` | Reinstall a kept installer: the newest (default, or `--version latest`), or the one matching `--version`. Refuses when the newest kept build is older than the published one — run `run` first, or name a version. |
| `status` | Show installed, latest, pending, account, health, last error. |
| `schedule` | Register the daily run: a Windows scheduled task, or a systemd user timer on Linux. |
| `tui` | Interactive control panel. |
| `gui` | Desktop window: status, check, changelog, update, sign in, rollback, install a file. |

Exit codes: `0` up to date, `10` installed, `20` deferred (DAW running),
`30` error, `40` needs a 2FA code.

## Using the window

```powershell
uv run --script morningdaw_update.py gui
```

The window that shows installed vs. newest version, pending install, whether
MorningDAW is running, the signed-in account, the health verdict and the last
successful run — and can act on them: **Update now**, **Sign in**, **Rollback**
and **Install file…**, plus **Changelog** and **Refresh**.

![The morningdaw-update window](https://raw.githubusercontent.com/LacklusterOpsec/morningdaw-update/main/docs/window.png)

Every action calls the engine function the CLI uses, so outcomes and exit codes
match the command line; the window never writes `state.json` itself. Long work
runs on a worker thread and the download shows a progress bar. If the account
needs a two-factor code, a dialog asks for it and the same run continues.
Installing raises the usual UAC prompt, which appears over the window.

It does not register or remove the daily task — that needs elevation and stays a
CLI concern.

Only one window runs per session; launching a second says one is already open and
exits. Started from a terminal it keeps a console window attached — hiding that
needs `pythonw` or packaging, which isn't done.

## Platforms

| Platform | State |
| --- | --- |
| Windows | supported — the reference path: Inno installer, Scheduled Task, Event Log + toast |
| Linux | supported — portable directory install, systemd user timer, `notify-send` |
| macOS | not yet — the payload is a `.pkg` needing root and macOS 12 or newer; see `docs/platforms.md` |

On Linux, `run` installs to `~/Applications/MorningDAW` and symlinks
`~/.local/bin/morningdaw`; no root is needed. `schedule` writes
`~/.config/systemd/user/morningdaw-update.{service,timer}` and enables the timer,
so a working user session bus is required. Credentials go to Secret Service, so
the same desktop-session requirement applies to `login`.

Anything the platform does not implement refuses with a message and exit `30`
rather than guessing or falling back to another platform's build.

## Scheduling

```powershell
uv run --script morningdaw_update.py schedule --time 03:00
```

Registers a daily task that runs elevated. Windows only allows a silent install
from an elevated task, so this step needs one UAC confirmation; after that the
task runs without prompting.

The task also gets a **logon trigger**, so a 03:00 run missed because the machine
was asleep or you were signed out happens as soon as you sign in. Two flags
change that:

| Flag | Effect |
| --- | --- |
| `--no-logon` | daily trigger only |
| `--s4u` | run whether or not you are signed in, without storing your password |

`--s4u` closes the "nobody is logged in at 03:00" gap, but the task then runs in
session 0: toast notifications are not shown (the Event Log entry still is), and
the token has no network credentials, so anything that needs a share or a domain
resource will fail. HTTPS to the update server is unaffected.

If MorningDAW is open when the task fires, the install is deferred and retried
the next day. The TUI shows the pending version.

## Safety

- The zip is checked with `zipfile.testzip()` and, when the archive ships a
  `.sha256`, against that checksum before anything is installed.
- The installer runs with Inno Setup's `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART`.
- A refused elevation or a failing installer is reported as a failure: the update
  stays pending and the next run tries again, rather than being recorded as done.
- The last three installers are kept so `rollback` works.
- Nothing is installed while `MorningDaw.exe` is running.
- Every run appends to `%LOCALAPPDATA%\morningdaw-update\logs\`.

## Being told when it breaks

The daily run is unattended, so a failure has to be able to reach you.

A run counts as **unhealthy** when it errors, when it needs a 2FA code it cannot
supply, when it is deferred twice in a row because MorningDAW is still running,
or when no run has succeeded within the staleness window.

An unhealthy run writes an entry to the Windows Application event log and, if a
desktop session is logged on, raises a notification. Both name the reason, the
installed and newest known versions, and today's log file under
`%LOCALAPPDATA%\morningdaw-update\logs\`.

- **The same failure is not repeated daily.** It is reported once, then again
  only after `MORNINGDAW_REMIND_DAYS` (default `3`) has passed or a different
  failure appears.
- `MORNINGDAW_STALE_DAYS` (default `7`) sets how long without a successful run
  counts as stale. A run that succeeds after a gap clears it without a
  notification; a run that fails after a gap says how long the gap was.
- `run --no-notify` suppresses notifications for one invocation and records
  nothing, so the next normal run still reports the outstanding failure.
- `MORNINGDAW_NO_NOTIFY=1` does the same for a whole environment.
- **No logged-on session means no toast.** A run under a service, another user's
  session, or a locked-down desktop still writes the event log entry — that text
  lives in the event's details, not in its one-line summary.

`status` and the TUI show the same verdict (`health`, `last success`,
`failed runs`), so you can check without waiting to be told.

## Where things live

```
%LOCALAPPDATA%\morningdaw-update\
  state.json          installed/latest/pending, history
  feed.json           cached product feed (20 h)
  installers\         kept zips
  logs\               one log per day
  run.cmd             wrapper used by the scheduled task
```

Credentials live in the OS keychain — Windows Credential Manager, Secret Service
on Linux — never in a file.

## Notes

- The token returned by the backend is short-lived. The script signs in again
  for each update rather than storing a token.
- If the account has 2FA enabled, the scheduled run cannot complete the login;
  it exits `40` and the TUI or an interactive `run` will prompt for the code.

## License

MIT — see [LICENSE](https://github.com/LacklusterOpsec/morningdaw-update/blob/main/LICENSE). Report security problems privately as described in
[SECURITY.md](https://github.com/LacklusterOpsec/morningdaw-update/blob/main/SECURITY.md); never paste credentials or session tokens into an
issue.
