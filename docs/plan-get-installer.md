# Plan: getting the installer out of the library page

## The thing that is blocking you

There is no download link to give a download manager. The store does not hand
out a URL, signed or otherwise. The download is an **authenticated POST**:

```
POST /api/backend/user_library.php
Authorization: <GUID>
multipart/form-data: req=download_software_version
                    data={"version_id":294,"user_id":12345,"variant":"installer"}
                    token=<GUID>
```

The browser only "downloads" because it submits a hidden form into an iframe and
saves the response body. Anything that takes a URL and does a GET (IDM, aria2,
JDownloader, `wget`, "Save link as") can never start it — it has no way to send
the POST body or the `Authorization` header. So the plan is not "find the link";
it is "replay the POST".

The GUID is also short-lived, so even a captured POST is good for minutes, not
days. That is by design — see `docs/api.md` §2–§4.

## Path A — check the browser first (30 seconds)

Before replaying anything, confirm the zip is not already on disk. The iframe
response saves like any other download, often to the default folder rather than
where you expected:

```powershell
Get-ChildItem "$env:USERPROFILE\Downloads","$env:TEMP" -Filter "MorningDAW-*.zip" -Recurse -ErrorAction SilentlyContinue |
  Select-Object LastWriteTime, Length, FullName
```

If that finds `MorningDAW-1.7.7-build-*.zip`, skip to "Install it" below. Also
check Edge/Chrome `edge://downloads` / `chrome://downloads` for a blocked
"insecure download" entry and choose Keep.

## Path B — replay the POST from DevTools (no credentials needed in the repo)

1. Signed in on `edu.morningdewmedia.com`, open the library / product page.
2. F12 → **Network**, tick **Preserve log**, clear it.
3. Click the download button once.
4. Find the `user_library.php` request whose body contains
   `download_software_version`. The iframe's own document request is the one
   that carries the binary; the form-post that starts it has the same URL.
5. Right-click it → **Copy → Copy as cURL (cmd)**.
6. Re-run the command with an output path. Prefer **Copy as cURL (bash)** and
   run it under Git Bash, which needs no quoting surgery:

   ```powershell
   & 'C:\Program Files\Git\bin\bash.exe' -lc 'curl "https://edu.morningdewmedia.com/api/backend/user_library.php" -H "Authorization: <GUID>" -F "req=download_software_version" -F ''data={"version_id":294,"user_id":12345,"variant":"installer"}'' -F "token=<GUID>" -o /c/Users/<you>/Downloads/MorningDAW.zip'
   ```

   Copy as cURL (cmd) also works, but the `^` line continuations and the JSON
   quotes need fixing by hand; rebuild it instead with explicit `curl.exe -F`
   arguments in PowerShell, single-quoting the JSON field.
7. Sanity-check the result — the failure mode is a 200 with a JSON error body:

   ```powershell
   $f = "C:\Users\<you>\Downloads\MorningDAW.zip"
   (Get-Item $f).Length / 1MB
   Get-Content $f -TotalCount 1        # must NOT be '{"status":"UNAUTHORIZED"...}'
   ```

   Anything under ~1 MB is an error page, not the installer.

**Treat the copied command as a password.** It contains the session GUID; paste
it into this chat only if you want me to run it for you.

## Path C — let the repo do it (same POST, no DevTools)

```powershell
uv run --script morningdaw_update.py login     # stores creds in Credential Manager
uv run --script morningdaw_update.py run       # check + POST download + verify + install
```

Blocked right now: Credential Manager has no `morningdaw-update` entry, and
`state.json` still says `no stored credentials`. Last real attempt was
2026-11-20; everything since has been a dry run. If the account has 2FA, `login`
prompts for the code interactively — that is the intended flow, and the reason a
scheduled run exits `40` instead of failing hard.

## Install it

```powershell
uv run --script morningdaw_update.py install "C:\Users\<you>\Downloads\MorningDAW.zip"
```

It verifies the zip (`testzip`, plus any `.sha256` inside), refuses while
`MorningDaw.exe` is running, and runs the installer `/VERYSILENT`. Nightly task
install without UAC only works when registered via `schedule`.

## Side experiment (optional, 2 minutes)

Worth knowing whether the endpoint answers GET at all, in case a future download
manager could work with a URL:

```powershell
curl.exe -i "https://edu.morningdewmedia.com/api/backend/user_library.php?req=get_user_downloads"
```

If that returns the same JSON-shaped error as a POST with a bad token, it is
POST-only and the download-manager idea is dead for good. If it returns
`UNAUTHORIZED` in a way that implies argument parsing, a `?token=` variant might
be worth probing — but only with a throwaway login, since it puts the token in
URLs and logs.

## Recommended order

1. Path A (maybe it is already downloaded).
2. Path C if you are willing to hand the script your password — it is the
   repeatable fix and makes the daily task work.
3. Path B when you want a one-off without storing credentials.
4. Forget the download manager; it is architecturally the wrong tool here.
