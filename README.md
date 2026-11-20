# morningdaw-update

Keeps [MorningDAW](https://edu.morningdewmedia.com/product/morningdaw) up to date
without opening the store, signing in, and clicking download.

The app updates every few days. This script checks the public product feed, and
when there is a new build it signs in to your Morningdew account, downloads the
Windows installer from your library, and installs it silently — but only when
the DAW is not running.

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

Full details, including the exact form fields, are in [docs/api.md](docs/api.md).

## Install

```powershell
uv run --script morningdaw_update.py login      # stores credentials in Credential Manager
uv run --script morningdaw_update.py check      # is there a new build?
uv run --script morningdaw_update.py run        # check + download + install
```

`uv` resolves the dependencies from the script header; there is no venv to
manage.

## Commands

| Command | What it does |
| --- | --- |
| `check` | Compare installed vs. latest. `--json` for scripts, `--notes` for the changelog. |
| `login` | Store email + password in Windows Credential Manager. Run once. |
| `run` | The daily job: check, sign in, download, verify, install. |
| `install` | Install a zip you already downloaded. |
| `rollback` | Reinstall a kept zip (the last 3 are kept). |
| `status` | Show installed, latest, pending, account, last error. |
| `schedule` | Register the daily Windows task (elevated, no UAC prompt). |
| `tui` | Interactive control panel. |

Exit codes: `0` up to date, `10` installed, `20` deferred (DAW running),
`30` error, `40` needs a 2FA code.

## Scheduling

```powershell
uv run --script morningdaw_update.py schedule --time 03:00
```

Registers a daily task that runs elevated. Windows only allows a silent install
from an elevated task, so this step needs one UAC confirmation; after that the
task runs without prompting.

If MorningDAW is open when the task fires, the install is deferred and retried
the next day. The TUI shows the pending version.

## Safety

- The zip is checked with `zipfile.testzip()` and, when the archive ships a
  `.sha256`, against that checksum before anything is installed.
- The installer runs with Inno Setup's `/VERYSILENT /SUPPRESSMSGBOXES /NORESTART`.
- The last three installers are kept so `rollback` works.
- Nothing is installed while `MorningDaw.exe` is running.
- Every run appends to `%LOCALAPPDATA%\morningdaw-update\logs\`.

## Where things live

```
%LOCALAPPDATA%\morningdaw-update\
  state.json          installed/latest/pending, history
  feed.json           cached product feed (20 h)
  installers\         kept zips
  logs\               one log per day
  run.cmd             wrapper used by the scheduled task
```

Credentials live in Windows Credential Manager under the service name
`morningdaw-update`, not in a file.

## Notes

- The token returned by the backend is short-lived. The script signs in again
  for each update rather than storing a token.
- If the account has 2FA enabled, the scheduled run cannot complete the login;
  it exits `40` and the TUI or an interactive `run` will prompt for the code.
- This is a personal updater for an account you own. It reads your own library
  and downloads the installer you are entitled to. It does not bypass licensing.
