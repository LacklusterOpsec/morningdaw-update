#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "httpx>=0.27",
#   "keyring>=25",
#   "rich>=13",
#   "textual>=0.80",
# ]
# ///
"""
morningdaw-update — unattended updater for MorningDAW (Morningdew Media AB).

MorningDAW ships new builds every few days. The download lives behind the
Morningdew education account (edu.morningdewmedia.com), so the only way to get
it is to sign in and pull it from the user's library. This script does that
without a browser:

    check      anonymous product feed vs. installed version
    login      store credentials in Windows Credential Manager
    run        check -> login -> download -> verify -> silent install
    install    install a zip that was already downloaded
    rollback   reinstall a kept zip
    status     print current state
    schedule   register / remove the daily Windows scheduled task
    tui        interactive terminal UI

Exit codes (for the scheduler):
    0   no update available
    10  update installed
    20  update deferred (MorningDAW was running)
    30  error
    40  login needs a 2FA code

The API surface was reverse engineered from the shipped app and the web client:

    GET  /api/backend/products.php?req=get_products
         public catalog; product code "MORNINGDAW" -> items[].latest_version
    POST /api/backend/login.php
         form: req=sign_in, data={"email":...,"password":...}
         -> {"status":"OK","data":{"Id":...},"userSession":{"data":{"GUID":...}}}
         -> {"status":"NEEDS_2FA","data":{"challenge":...}}
         form: req=sign_in_totp, data={"challenge":...,"code":...}
    POST /api/backend/user_library.php      (Authorization: <GUID>)
         form: req=get_user_downloads, data={"user_id":...}
    POST /api/backend/user_library.php
         form: req=download_software_version,
               data={"version_id":...,"user_id":...,"variant":"installer"},
               token=<GUID>          -> binary zip
"""

from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

# --------------------------------------------------------------------------
# constants
# --------------------------------------------------------------------------

BASE_URL = "https://edu.morningdewmedia.com"
FEED_URL = f"{BASE_URL}/api/backend/products.php?req=get_products"
LOGIN_URL = f"{BASE_URL}/api/backend/login.php"
LIBRARY_URL = f"{BASE_URL}/api/backend/user_library.php"

PRODUCT_CODE = "MORNINGDAW"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
KEYRING_SERVICE = "morningdaw-update"
TASK_NAME = "MorningDAW Update"

EXIT_OK = 0
EXIT_UPDATED = 10
EXIT_DEFERRED = 20
EXIT_ERROR = 30
EXIT_NEEDS_2FA = 40

FEED_TTL = timedelta(hours=20)
INSTALL_TIMEOUT = 600  # seconds to wait for the installer to finish
KEEP_ZIPS = 3

APP_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "morningdaw-update"
INSTALLER_DIR = APP_DIR / "installers"
LOG_DIR = APP_DIR / "logs"
STATE_FILE = APP_DIR / "state.json"
FEED_CACHE = APP_DIR / "feed.json"
RUN_WRAPPER = APP_DIR / "run.cmd"

IS_WINDOWS = sys.platform == "win32"
log = logging.getLogger("morningdaw-update")


# --------------------------------------------------------------------------
# errors
# --------------------------------------------------------------------------


class UpdaterError(RuntimeError):
    """Something went wrong that the user should see."""


class AuthError(UpdaterError):
    """Login failed."""


class Needs2FA(UpdaterError):
    """Login needs a TOTP code."""

    def __init__(self, challenge: str):
        super().__init__("login needs a 2FA code")
        self.challenge = challenge


# --------------------------------------------------------------------------
# state
# --------------------------------------------------------------------------


@dataclass
class State:
    installed_version: str | None = None
    installed_build: str | None = None
    install_location: str | None = None
    latest_version: str | None = None
    latest_build: str | None = None
    latest_zip: str | None = None
    pending_version: str | None = None
    user_id: int | None = None
    email: str | None = None
    last_check: str | None = None
    last_run: str | None = None
    last_error: str | None = None
    history: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def load(cls) -> "State":
        if not STATE_FILE.exists():
            return cls()
        try:
            raw = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return cls()
        known = {f.name for f in cls.__dataclass_fields__.values()}
        return cls(**{k: v for k, v in raw.items() if k in known})

    def save(self) -> None:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        data = {f.name: getattr(self, f.name) for f in self.__dataclass_fields__.values()}
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(STATE_FILE)

    def record(self, event: str, **extra: Any) -> None:
        self.history.append({"at": now_iso(), "event": event, **extra})
        self.history = self.history[-40:]


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


# --------------------------------------------------------------------------
# logging
# --------------------------------------------------------------------------


def setup_logging(verbose: bool = False, quiet: bool = False) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s  %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S")
    file_handler = logging.FileHandler(
        LOG_DIR / f"run-{datetime.now():%Y%m%d}.log", encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    log.addHandler(file_handler)
    log.setLevel(logging.DEBUG if verbose else logging.INFO)

    if not quiet:
        console = logging.StreamHandler()
        console.setFormatter(fmt)
        console.setLevel(logging.DEBUG if verbose else logging.INFO)
        log.addHandler(console)


# --------------------------------------------------------------------------
# versions
# --------------------------------------------------------------------------


def version_tuple(value: str | None) -> tuple[int, ...]:
    """'1.7.7' -> (1, 7, 7). Non-numeric suffixes are ignored."""
    if not value:
        return ()
    return tuple(int(n) for n in re.findall(r"\d+", str(value)))


def version_newer(candidate: str | None, current: str | None) -> bool:
    a, b = version_tuple(candidate), version_tuple(current)
    if not a:
        return False
    if not b:
        return True
    width = max(len(a), len(b))
    return a + (0,) * (width - len(a)) > b + (0,) * (width - len(b))


def build_from_filename(name: str | None) -> str | None:
    if not name:
        return None
    m = re.search(r"build[ _-]?(\d+)", name, re.I)
    return m.group(1) if m else None


# --------------------------------------------------------------------------
# installed copy (registry)
# --------------------------------------------------------------------------


def read_installed() -> dict[str, str | None]:
    """Read MorningDAW's uninstall entry from the registry."""
    empty = {"version": None, "build": None, "location": None, "uninstall": None}
    if not IS_WINDOWS:
        return empty
    import winreg

    roots = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, path in roots:
        try:
            key = winreg.OpenKey(hive, path)
        except OSError:
            continue
        with key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                try:
                    sub_name = winreg.EnumKey(key, i)
                except OSError:
                    break
                try:
                    sub = winreg.OpenKey(key, sub_name)
                except OSError:
                    continue
                with sub:
                    display = _reg_value(sub, "DisplayName") or ""
                    if "morningdaw" not in display.lower():
                        continue
                    version = _reg_value(sub, "DisplayVersion")
                    build = build_from_filename(display)
                    return {
                        "version": version,
                        "build": build,
                        "location": _reg_value(sub, "InstallLocation"),
                        "uninstall": _reg_value(sub, "UninstallString"),
                    }
    return empty


def _reg_value(key: Any, name: str) -> str | None:
    import winreg

    try:
        value, _ = winreg.QueryValueEx(key, name)
        return str(value)
    except OSError:
        return None


# --------------------------------------------------------------------------
# http
# --------------------------------------------------------------------------


def _client() -> "httpx.Client":
    import httpx

    return httpx.Client(
        headers={"User-Agent": USER_AGENT, "Accept": "application/json,text/html,*/*"},
        timeout=httpx.Timeout(60.0, connect=20.0),
        follow_redirects=True,
    )


def _request(client: "httpx.Client", method: str, url: str, **kwargs: Any) -> "httpx.Response":
    """Request with a small retry loop that honours Retry-After."""
    import httpx

    last: Exception | None = None
    for attempt in range(3):
        try:
            response = client.request(method, url, **kwargs)
        except httpx.HTTPError as exc:
            last = exc
            time.sleep(1 + attempt * 2)
            continue
        if response.status_code in (429, 500, 502, 503, 504):
            wait = _retry_after(response, default=2 + attempt * 3)
            log.warning("HTTP %s from %s, retrying in %ss", response.status_code, url, wait)
            time.sleep(wait)
            last = UpdaterError(f"HTTP {response.status_code}")
            continue
        return response
    raise UpdaterError(f"request failed after retries: {last}")


def _retry_after(response: "httpx.Response", default: int) -> int:
    value = response.headers.get("retry-after", "")
    try:
        return max(1, min(60, int(value)))
    except ValueError:
        return default


def _form(fields: dict[str, str]) -> dict[str, Any]:
    """Multipart form fields, matching the web client's FormData."""
    return {"files": {k: (None, v) for k, v in fields.items()}}


def _json_body(response: "httpx.Response") -> dict[str, Any]:
    """The backend answers JSON with a text/html content type."""
    text = response.text.strip()
    if not text.startswith("{"):
        raise UpdaterError(f"expected JSON, got {text[:120]!r}")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise UpdaterError(f"malformed JSON from server: {exc}") from exc


# --------------------------------------------------------------------------
# feed
# --------------------------------------------------------------------------


def fetch_feed(force: bool = False) -> dict[str, Any]:
    """Public product catalogue. Cached for FEED_TTL unless forced."""
    if not force and FEED_CACHE.exists():
        try:
            cached = json.loads(FEED_CACHE.read_text(encoding="utf-8"))
            fetched = datetime.fromisoformat(cached["_fetched_at"])
            if datetime.now(timezone.utc) - fetched < FEED_TTL:
                return cached
        except (OSError, KeyError, ValueError):
            pass

    with _client() as client:
        response = _request(client, "GET", FEED_URL)
    if response.status_code != 200:
        raise UpdaterError(f"feed returned HTTP {response.status_code}")
    payload = _json_body(response)
    payload["_fetched_at"] = datetime.now(timezone.utc).isoformat()
    APP_DIR.mkdir(parents=True, exist_ok=True)
    FEED_CACHE.write_text(json.dumps(payload), encoding="utf-8")
    return payload


def product_from_feed(feed: dict[str, Any]) -> dict[str, Any]:
    for product in feed.get("data") or []:
        if str(product.get("code", "")).upper() == PRODUCT_CODE:
            return product
    raise UpdaterError(f"product {PRODUCT_CODE} not found in feed")


def windows_item(product: dict[str, Any]) -> dict[str, Any]:
    for item in product.get("items") or []:
        platform = str(item.get("software_platform") or "").lower()
        if "win" in platform:
            return item
    raise UpdaterError("no Windows build in the feed")


@dataclass
class Release:
    version: str
    build: str | None
    notes: str
    filename: str | None
    platform: str

    @property
    def display(self) -> str:
        return f"{self.version} (build {self.build})" if self.build else self.version


def latest_release(feed: dict[str, Any]) -> Release:
    item = windows_item(product_from_feed(feed))
    latest = item.get("latest_version") or {}
    version = str(latest.get("version_label") or "").strip()
    if not version:
        raise UpdaterError("feed has no version label")
    filename = latest.get("filename")
    return Release(
        version=version,
        build=build_from_filename(filename),
        notes=str(latest.get("description") or ""),
        filename=filename,
        platform=str(item.get("software_platform") or "windows"),
    )


# --------------------------------------------------------------------------
# credentials
# --------------------------------------------------------------------------


def _keyring() -> Any:
    import keyring

    return keyring


def stored_email() -> str | None:
    try:
        return _keyring().get_password(KEYRING_SERVICE, "email")
    except Exception:  # keyring backends can raise anything
        return None


def stored_password() -> str | None:
    try:
        return _keyring().get_password(KEYRING_SERVICE, "password")
    except Exception:
        return None


def store_credentials(email: str, password: str) -> None:
    kr = _keyring()
    kr.set_password(KEYRING_SERVICE, "email", email)
    kr.set_password(KEYRING_SERVICE, "password", password)


def forget_credentials() -> None:
    kr = _keyring()
    for name in ("email", "password"):
        try:
            kr.delete_password(KEYRING_SERVICE, name)
        except Exception:
            pass


# --------------------------------------------------------------------------
# auth
# --------------------------------------------------------------------------


@dataclass
class Session:
    token: str
    user_id: int | None = None
    user_type: int | None = None
    email: str | None = None


def login(email: str, password: str, totp_code: str | None = None, challenge: str | None = None) -> Session:
    fields = {
        "req": "sign_in_totp" if totp_code else "sign_in",
        "data": json.dumps(
            {"challenge": challenge, "code": totp_code}
            if totp_code
            else {"email": email, "password": password}
        ),
    }
    with _client() as client:
        response = _request(client, "POST", LOGIN_URL, **_form(fields))
    body = _json_body(response)
    status = str(body.get("status") or "")

    if status == "OK":
        session = _session_from_body(body)
        if session is None:
            raise AuthError("login succeeded but no token was returned")
        return session

    if status == "NEEDS_2FA":
        payload = body.get("data") or {}
        code = payload.get("challenge") or body.get("challenge")
        if not code:
            raise AuthError("2FA requested but no challenge was returned")
        raise Needs2FA(str(code))

    reason = body.get("status_reason") or body.get("result") or status or "unknown error"
    raise AuthError(f"login failed: {reason}")


def _session_from_body(body: dict[str, Any]) -> Session | None:
    session_block = body.get("userSession") or {}
    token = (session_block.get("data") or {}).get("GUID") or session_block.get("GUID")
    if not token:
        return None
    user = body.get("data") or {}
    return Session(
        token=str(token),
        user_id=_as_int(user.get("Id")),
        user_type=_as_int(user.get("UserType")),
        email=user.get("Email"),
    )


def _as_int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def sign_in(state: State, interactive: bool = True) -> Session:
    """Log in using stored credentials, prompting for a 2FA code if needed."""
    email = state.email or stored_email()
    password = stored_password()
    if not email or not password:
        raise AuthError("no stored credentials; run `morningdaw-update login` first")

    try:
        session = login(email, password)
    except Needs2FA as challenge:
        if not interactive:
            raise
        code = _prompt_2fa()
        session = login(email, password, totp_code=code, challenge=challenge.challenge)

    if session.user_id:
        state.user_id = session.user_id
    state.email = session.email or email
    return session


def _prompt_2fa() -> str:
    from rich.prompt import Prompt

    return Prompt.ask("Two-factor code")


# --------------------------------------------------------------------------
# library + download
# --------------------------------------------------------------------------


def fetch_library(session: Session, user_id: int) -> list[dict[str, Any]]:
    fields = {"req": "get_user_downloads", "data": json.dumps({"user_id": user_id})}
    with _client() as client:
        response = _request(
            client, "POST", LIBRARY_URL, headers={"Authorization": session.token}, **_form(fields)
        )
    body = _json_body(response)
    if str(body.get("status") or "").upper() not in ("OK", "SUCCESS"):
        raise UpdaterError(f"library request failed: {body.get('result') or body.get('status')}")
    data = body.get("data")
    return data if isinstance(data, list) else []


def windows_library_entry(library: list[dict[str, Any]]) -> dict[str, Any]:
    for entry in library:
        platform = str(entry.get("platform") or entry.get("software_platform") or "").lower()
        name = str(entry.get("name") or "").lower()
        if "win" in platform or "win" in name:
            return entry
    raise UpdaterError("no Windows entry in the user library")


def newest_version_id(entry: dict[str, Any]) -> int:
    latest = entry.get("latest_version") or {}
    version_id = _as_int(latest.get("id"))
    if version_id is None:
        raise UpdaterError("library entry has no version id")
    return version_id


def download_installer(session: Session, user_id: int, version_id: int, dest: Path) -> Path:
    """POST the download action and stream the zip to disk."""
    fields = {
        "req": "download_software_version",
        "data": json.dumps(
            {"version_id": version_id, "user_id": user_id, "variant": "installer"}
        ),
        "token": session.token,
    }
    headers = {"Authorization": session.token, "Accept": "application/octet-stream,*/*"}
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_suffix(dest.suffix + ".part")

    with _client() as client:
        with client.stream("POST", LIBRARY_URL, headers=headers, **_form(fields)) as response:
            if response.status_code != 200:
                raise UpdaterError(f"download returned HTTP {response.status_code}")
            content_type = response.headers.get("content-type", "").lower()
            if "text/html" in content_type or "application/json" in content_type:
                response.read()
                text = response.text.strip()
                try:
                    body = json.loads(text)
                    message = body.get("result") or body.get("status") or text
                except json.JSONDecodeError:
                    message = text[:200]
                raise UpdaterError(f"download refused: {message}")
            with partial.open("wb") as handle:
                for chunk in response.iter_bytes(1024 * 256):
                    handle.write(chunk)

    size = partial.stat().st_size
    if size < 1024:
        partial.unlink(missing_ok=True)
        raise UpdaterError(f"downloaded file is suspiciously small ({size} bytes)")
    partial.replace(dest)
    log.info("downloaded %s (%.1f MB)", dest.name, size / 1_048_576)
    return dest


# --------------------------------------------------------------------------
# verify
# --------------------------------------------------------------------------


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_zip(path: Path) -> dict[str, Any]:
    """Basic integrity plus any checksum shipped inside the zip."""
    result: dict[str, Any] = {"sha256": sha256_file(path), "checksum_ok": None, "notes": []}
    try:
        with zipfile.ZipFile(path) as archive:
            bad = archive.testzip()
            if bad:
                raise UpdaterError(f"zip is corrupt at {bad}")
            names = archive.namelist()
            checksums = [n for n in names if n.lower().endswith((".sha256", ".sha256sum", ".txt"))]
            for name in checksums:
                text = archive.read(name).decode("utf-8", "replace")
                match = re.search(r"\b([0-9a-fA-F]{64})\b", text)
                if not match:
                    continue
                expected = match.group(1).lower()
                targets = [n for n in names if n.lower().endswith((".exe", ".zip"))]
                for target in targets:
                    actual = hashlib.sha256(archive.read(target)).hexdigest()
                    if actual == expected:
                        result["checksum_ok"] = True
                        result["notes"].append(f"{target} matches {name}")
                        return result
                result["checksum_ok"] = False
                result["notes"].append(f"{name} does not match the installer")
                return result
    except zipfile.BadZipFile as exc:
        raise UpdaterError(f"not a valid zip: {exc}") from exc
    return result


# --------------------------------------------------------------------------
# install
# --------------------------------------------------------------------------


def is_running() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        output = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq MorningDaw.exe", "/NH"],
            capture_output=True,
            text=True,
            timeout=20,
            creationflags=subprocess.CREATE_NO_WINDOW,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "morningdaw.exe" in output.lower()


def is_admin() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def find_installer(root: Path) -> Path:
    candidates = sorted(root.rglob("*.exe"))
    if not candidates:
        raise UpdaterError("no installer executable found in the zip")
    preferred = [p for p in candidates if re.search(r"setup|install|morningdaw", p.name, re.I)]
    return (preferred or candidates)[0]


def install_zip(zip_path: Path, state: State, force: bool = False) -> int:
    if is_running() and not force:
        log.warning("MorningDAW is running; deferring the install")
        state.pending_version = state.latest_version
        state.record("deferred", version=state.latest_version)
        state.save()
        return EXIT_DEFERRED

    work = Path(tempfile.mkdtemp(prefix="morningdaw-"))
    try:
        with zipfile.ZipFile(zip_path) as archive:
            archive.extractall(work)
        installer = find_installer(work)
        log.info("running installer %s", installer.name)
        params = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /SP-"
        if is_admin():
            subprocess.run([str(installer), *params.split()], check=False, timeout=INSTALL_TIMEOUT)
        else:
            _run_elevated(installer, params)
            _wait_for_version(state.latest_version)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    installed = read_installed()
    if installed["version"]:
        state.installed_version = installed["version"]
        state.installed_build = installed["build"]
        state.install_location = installed["location"]
    state.pending_version = None
    state.record("installed", version=state.installed_version)
    state.save()
    return EXIT_UPDATED


def _run_elevated(installer: Path, params: str) -> None:
    rc = ctypes.windll.shell32.ShellExecuteW(
        None, "runas", str(installer), params, str(installer.parent), 1
    )
    if rc <= 32:
        raise UpdaterError(f"elevation was refused (code {rc})")


def _wait_for_version(expected: str | None, timeout: int = INSTALL_TIMEOUT) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        current = read_installed()["version"]
        if current and (not expected or not version_newer(expected, current)):
            return
        time.sleep(5)
    log.warning("installer did not finish within %ss", timeout)


# --------------------------------------------------------------------------
# housekeeping
# --------------------------------------------------------------------------


def prune_installers() -> None:
    if not INSTALLER_DIR.exists():
        return
    zips = sorted(
        INSTALLER_DIR.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True
    )
    for old in zips[KEEP_ZIPS:]:
        old.unlink(missing_ok=True)


def save_zip_name(version: str, build: str | None, filename: str | None = None) -> Path:
    """Prefer the server's filename; fall back to a predictable one."""
    if filename and filename.lower().endswith(".zip"):
        safe = re.sub(r"[^A-Za-z0-9._-]+", "-", filename)
        return INSTALLER_DIR / safe
    suffix = f"-build{build}" if build else ""
    return INSTALLER_DIR / f"MorningDAW-{version}{suffix}-Windows.zip"


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------


def cmd_check(args: argparse.Namespace) -> int:
    state = State.load()
    installed = read_installed()
    state.installed_version = installed["version"]
    state.installed_build = installed["build"]
    state.install_location = installed["location"]

    release = latest_release(fetch_feed(force=args.force))
    state.latest_version = release.version
    state.latest_build = release.build
    state.last_check = now_iso()
    state.save()

    update = version_newer(release.version, installed["version"])
    if args.json:
        print(
            json.dumps(
                {
                    "installed": installed["version"],
                    "installed_build": installed["build"],
                    "latest": release.version,
                    "latest_build": release.build,
                    "update_available": update,
                    "filename": release.filename,
                },
                indent=2,
            )
        )
        return EXIT_UPDATED if update else EXIT_OK

    from rich.console import Console
    from rich.markdown import Markdown

    console = Console()
    console.print(f"[bold]MorningDAW[/bold]  installed [cyan]{installed['version'] or 'unknown'}[/cyan]")
    console.print(f"                     latest    [cyan]{release.display}[/cyan]")
    if update:
        console.print(f"[green]Update available[/green] — {release.filename or 'installer'}")
        if args.notes and release.notes:
            console.print()
            console.print(Markdown(release.notes))
    else:
        console.print("[dim]Already up to date.[/dim]")
    return EXIT_UPDATED if update else EXIT_OK


def cmd_login(args: argparse.Namespace) -> int:
    from rich.prompt import Prompt

    state = State.load()
    email = args.email or stored_email() or Prompt.ask("Morningdew email")
    password = args.password or stored_password() or Prompt.ask("Password", password=True)

    try:
        session = login(email, password)
    except Needs2FA as challenge:
        code = Prompt.ask("Two-factor code")
        session = login(email, password, totp_code=code, challenge=challenge.challenge)

    store_credentials(email, password)
    state.email = session.email or email
    state.user_id = session.user_id
    state.record("login", user_id=session.user_id)
    state.save()
    print(f"Signed in as {state.email} (user id {state.user_id}). Credentials stored.")
    return EXIT_OK


def cmd_run(args: argparse.Namespace) -> int:
    state = State.load()
    try:
        installed = read_installed()
        state.installed_version = installed["version"]
        state.installed_build = installed["build"]
        state.install_location = installed["location"]

        release = latest_release(fetch_feed(force=args.force))
        state.latest_version = release.version
        state.latest_build = release.build
        state.last_check = now_iso()

        if not version_newer(release.version, installed["version"]):
            log.info("up to date (%s)", installed["version"] or "unknown")
            state.last_error = None
            state.last_run = now_iso()
            state.save()
            return EXIT_OK

        log.info("update available: %s -> %s", installed["version"], release.display)
        if args.dry_run:
            log.info("dry run: would sign in and download %s", release.version)
            return EXIT_UPDATED

        session = sign_in(state, interactive=args.interactive)
        if not state.user_id:
            raise AuthError("no user id; run `morningdaw-update login` first")

        library = fetch_library(session, state.user_id)
        entry = windows_library_entry(library)
        version_id = newest_version_id(entry)
        library_version = entry.get("latest_version") or {}
        library_filename = str(library_version.get("filename") or "")
        library_label = str(library_version.get("version_label") or release.version)
        log.info("library version %s (id %s)", library_label, version_id)

        build = build_from_filename(library_filename) or release.build
        state.latest_build = build
        state.latest_version = library_label
        target = save_zip_name(library_label, build, library_filename)

        download_installer(session, state.user_id, version_id, target)
        verify = verify_zip(target)
        state.latest_zip = str(target)
        state.record("downloaded", version=library_label, sha256=verify["sha256"])

        if verify["checksum_ok"] is False:
            raise UpdaterError("checksum mismatch; refusing to install")

        code = install_zip(target, state, force=args.force)
        prune_installers()
        state.last_error = None
        state.last_run = now_iso()
        state.save()
        return code
    except Needs2FA:
        state.last_error = "2FA code required"
        state.record("needs_2fa")
        state.save()
        log.error("login needs a 2FA code; run `morningdaw-update login`")
        return EXIT_NEEDS_2FA
    except UpdaterError as exc:
        state.last_error = str(exc)
        state.record("error", message=str(exc))
        state.save()
        log.error("%s", exc)
        return EXIT_ERROR


def cmd_install(args: argparse.Namespace) -> int:
    state = State.load()
    zip_path = Path(args.zip) if args.zip else (
        Path(state.latest_zip) if state.latest_zip else None
    )
    if not zip_path or not zip_path.exists():
        raise UpdaterError("no zip to install; run `run` first or pass --zip")
    verify = verify_zip(zip_path)
    log.info("zip sha256 %s", verify["sha256"])
    return install_zip(zip_path, state, force=args.force)


def cmd_rollback(args: argparse.Namespace) -> int:
    if not INSTALLER_DIR.exists():
        raise UpdaterError("no kept installers")
    zips = sorted(INSTALLER_DIR.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not zips:
        raise UpdaterError("no kept installers")
    target = next((z for z in zips if args.version and args.version in z.name), zips[0])
    state = State.load()
    print(f"Rolling back with {target.name}")
    return install_zip(target, state, force=True)


def cmd_status(args: argparse.Namespace) -> int:
    state = State.load()
    installed = read_installed()
    from rich.console import Console
    from rich.table import Table

    table = Table(title="MorningDAW updater", show_header=False)
    table.add_column("key", style="dim")
    table.add_column("value")
    table.add_row("installed", installed["version"] or "unknown")
    table.add_row("install path", installed["location"] or "unknown")
    table.add_row("latest known", state.latest_version or "unknown")
    table.add_row("pending", state.pending_version or "none")
    table.add_row("running", "yes" if is_running() else "no")
    table.add_row("account", state.email or "not signed in")
    table.add_row("last check", state.last_check or "never")
    table.add_row("last run", state.last_run or "never")
    table.add_row("last error", state.last_error or "none")
    table.add_row("state file", str(STATE_FILE))
    Console().print(table)
    return EXIT_OK


def cmd_schedule(args: argparse.Namespace) -> int:
    if args.remove:
        _run_powershell(
            f"Unregister-ScheduledTask -TaskName '{TASK_NAME}' -Confirm:$false -ErrorAction SilentlyContinue"
        )
        print("Scheduled task removed.")
        return EXIT_OK

    try:
        hour, minute = args.time.split(":")
    except ValueError:
        raise UpdaterError(f"--time must be HH:MM in 24-hour form, got {args.time!r}") from None
    if not (hour.isdigit() and minute.isdigit() and 0 <= int(hour) <= 23 and 0 <= int(minute) <= 59):
        raise UpdaterError(f"--time must be HH:MM in 24-hour form, got {args.time!r}")

    _write_wrapper()
    script = (
        f"$action = New-ScheduledTaskAction -Execute '{RUN_WRAPPER}' "
        f"-Argument 'run --quiet' -WorkingDirectory '{Path(__file__).parent}'; "
        f"$trigger = New-ScheduledTaskTrigger -Daily -At {hour}:{minute}; "
        f"$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable "
        f"-DontStopIfGoingOnBatteries -AllowStartIfOnBatteries "
        f"-ExecutionTimeLimit (New-TimeSpan -Hours 1); "
        f"$principal = New-ScheduledTaskPrincipal -UserId \"$env:USERDOMAIN\\$env:USERNAME\" "
        f"-RunLevel Highest -LogonType Interactive; "
        f"Register-ScheduledTask -TaskName '{TASK_NAME}' -Action $action -Trigger $trigger "
        f"-Settings $settings -Principal $principal -Force | Out-Null"
    )
    _run_powershell(script)
    print(f"Daily task registered for {args.time} (runs elevated, no prompt).")
    return EXIT_OK


def _write_wrapper() -> None:
    """Write a pass-through wrapper.

    The task supplies its own arguments (`run --quiet`); hardcoding them here as
    well made every scheduled invocation fail with "unrecognized arguments".
    """
    APP_DIR.mkdir(parents=True, exist_ok=True)
    RUN_WRAPPER.write_text(
        "@echo off\r\n"
        "rem Called by the MorningDAW Update scheduled task; forwards its arguments.\r\n"
        f'uv run --script "{Path(__file__).resolve()}" %*\r\n',
        encoding="utf-8",
    )


def _run_powershell(script: str) -> None:
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise UpdaterError(f"powershell failed: {result.stderr.strip() or result.stdout.strip()}")


def cmd_tui(args: argparse.Namespace) -> int:
    from morningdaw_tui import run_tui

    return run_tui()


# --------------------------------------------------------------------------
# cli
# --------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="morningdaw-update",
        description="Keep MorningDAW up to date without opening the store.",
    )
    parser.add_argument("--verbose", action="store_true", help="debug logging")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("check", help="compare installed and latest version")
    p.add_argument("--force", action="store_true", help="ignore the feed cache")
    p.add_argument("--json", action="store_true", help="machine-readable output")
    p.add_argument("--notes", action="store_true", help="show the changelog")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("login", help="store credentials in Credential Manager")
    p.add_argument("--email")
    p.add_argument("--password")
    p.set_defaults(func=cmd_login)

    p = sub.add_parser("run", help="check, download and install (the daily task)")
    p.add_argument("--force", action="store_true", help="ignore the feed cache")
    p.add_argument("--dry-run", action="store_true", help="stop before downloading")
    p.add_argument("--interactive", action="store_true", help="allow 2FA prompts")
    p.add_argument("--quiet", action="store_true", help="no console output")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("install", help="install a downloaded zip")
    p.add_argument("--zip")
    p.add_argument("--force", action="store_true", help="install even if the DAW is running")
    p.set_defaults(func=cmd_install)

    p = sub.add_parser("rollback", help="reinstall a kept zip")
    p.add_argument("--version", help="version substring to pick")
    p.set_defaults(func=cmd_rollback)

    p = sub.add_parser("status", help="show state")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("schedule", help="register or remove the daily task")
    p.add_argument("--time", default="03:00", help="HH:MM, default 03:00")
    p.add_argument("--remove", action="store_true")
    p.set_defaults(func=cmd_schedule)

    p = sub.add_parser("tui", help="interactive terminal UI")
    p.set_defaults(func=cmd_tui)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    setup_logging(args.verbose, getattr(args, "quiet", False))
    try:
        return int(args.func(args))
    except KeyboardInterrupt:
        return 130
    except UpdaterError as exc:
        log.error("%s", exc)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
