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
    login      store email + password in the OS keychain
    run        check -> sign in -> download -> verify -> silent install
    install    install a zip that was already downloaded
    rollback   reinstall a kept installer (newest, or one matching --version)
    status     print current state
    schedule   register / remove the daily run (Task Scheduler, or systemd timer)
    tui        interactive terminal UI
    gui        desktop window: status, check, changelog and actions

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
import tarfile
import tempfile
import time
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # imported lazily in the functions that use it
    import httpx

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

INSTALLER_STATUS_TEXT = {
    1: "setup was cancelled",
    2: "fatal error during setup",
    3: "this Windows version is not supported",
    4: "insufficient privileges",
    5: "not enough disk space",
}
KEEP_ZIPS = 3

DEFAULT_STALE_DAYS = 7
DEFAULT_REMIND_DAYS = 3
DEFAULT_DEFERRED_LIMIT = 2  # one deferral is normal; two in a row is not

def platform_key() -> str:
    """The library's vocabulary for this machine, not sys.platform's."""
    return {"win32": "windows", "linux": "linux", "darwin": "macos"}.get(
        sys.platform, sys.platform
    )


def default_state_dir(key: str) -> Path:
    if key == "windows":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "morningdaw-update"
    if key == "linux":
        base = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state")
        return base / "morningdaw-update"
    if key == "macos":
        return Path.home() / "Library" / "Application Support" / "morningdaw-update"
    return Path.home() / ".morningdaw-update"


PLATFORM_KEY = platform_key()
APP_DIR = default_state_dir(PLATFORM_KEY)
INSTALLER_DIR = APP_DIR / "installers"
LOG_DIR = APP_DIR / "logs"
STATE_FILE = APP_DIR / "state.json"
FEED_CACHE = APP_DIR / "feed.json"
RUN_WRAPPER = APP_DIR / ("run.cmd" if PLATFORM_KEY == "windows" else "run.sh")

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
    last_success: str | None = None
    consecutive_failures: int = 0
    consecutive_deferrals: int = 0
    last_notified_fingerprint: str | None = None
    last_notified_at: str | None = None
    history: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def load(cls) -> State:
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
    return datetime.now(UTC).astimezone().isoformat(timespec="seconds")


# --------------------------------------------------------------------------
# health
# --------------------------------------------------------------------------


@dataclass
class Health:
    """Whether the updater is doing its job, in a form every front-end can draw."""

    ok: bool
    reason: str
    fingerprint: str

    @property
    def verdict(self) -> str:
        return "healthy" if self.ok else "unhealthy"


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        log.warning("%s=%r is not a number; using %s", name, raw, default)
        return default
    return value if value >= 0 else default


def _env_flag(name: str) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return False
    return raw.strip().lower() not in ("", "0", "false", "no", "off")


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def _fingerprint(kind: str, detail: str | None = None) -> str:
    return hashlib.sha256(f"{kind}|{detail or ''}".encode()).hexdigest()[:16]


def assess_health(state: State, now: datetime | None = None) -> Health:
    """Judge the last run. Never guesses and never notifies; callers decide."""
    now = now or datetime.now(UTC).astimezone()
    stale_days = _env_int("MORNINGDAW_STALE_DAYS", DEFAULT_STALE_DAYS)

    if state.consecutive_failures > 0:
        detail = state.last_error or "the last run failed"
        return Health(False, detail, _fingerprint("error", detail))
    if state.consecutive_deferrals >= DEFAULT_DEFERRED_LIMIT:
        detail = f"MorningDAW was running for {state.consecutive_deferrals} runs in a row"
        return Health(False, detail, _fingerprint("deferred", "runs"))
    last_success = _parse_iso(state.last_success)
    if last_success is None:
        if state.last_run is None and state.last_check is None:
            return Health(True, "no runs recorded yet", _fingerprint("idle"))
        return Health(False, "no successful run has been recorded", _fingerprint("never"))
    age = now - last_success
    if age > timedelta(days=stale_days):
        return Health(
            False,
            f"no successful run in {age.days} days (window is {stale_days})",
            _fingerprint("stale"),
        )
    return Health(True, f"last success {state.last_success}", _fingerprint("ok"))


def record_outcome(state: State, code: int) -> None:
    """Update the durable health counters from a run's exit code."""
    if code in (EXIT_OK, EXIT_UPDATED):
        state.last_success = now_iso()
        state.consecutive_failures = 0
        state.consecutive_deferrals = 0
    elif code == EXIT_DEFERRED:
        state.consecutive_deferrals += 1
    else:
        state.consecutive_failures += 1


def _powershell(script: str, timeout: int = 20) -> bool:
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=flags,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("powershell failed: %s", exc)
        return False
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip().splitlines()
        log.warning("powershell exited %s: %s", result.returncode, detail[-1] if detail else "no output")
        return False
    return True


def _ps_text(value: str) -> str:
    """Carry a message into PowerShell without quoting it."""
    import base64

    return f"[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{base64.b64encode(value.encode()).decode()}'))"


def _notify_event_log(title: str, message: str) -> bool:
    if not IS_WINDOWS:
        return False
    text = _ps_text(f"{title}\n{message}")
    source = lambda name: f"[Diagnostics.EventLog]::WriteEntry('{name}', $text, 'Warning', 1)"  # noqa: E731
    script = (
        f"$text = {text}; "
        f"try {{ {source('MorningDAW Update')}; exit 0 }} catch {{}} "
        f"try {{ {source('Application')}; exit 0 }} catch {{}} exit 1"
    )
    return _powershell(script)


def _interactive_session() -> bool:
    if not IS_WINDOWS:
        return False
    return os.environ.get("SESSIONNAME", "").strip().lower() not in ("", "services")


def _notify_toast(title: str, message: str) -> bool:
    if not _interactive_session():
        log.info("no interactive session; skipping the toast")
        return False
    script = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "Add-Type -AssemblyName System.Drawing; "
        f"$title = {_ps_text(title)}; $text = {_ps_text(message)}; "
        "$n = New-Object System.Windows.Forms.NotifyIcon; "
        "$n.Icon = [System.Drawing.SystemIcons]::Warning; "
        "$n.Visible = $true; "
        "$n.ShowBalloonTip(10000, $title, $text, "
        "[System.Windows.Forms.ToolTipIcon]::Warning); "
        "Start-Sleep -Milliseconds 6000; $n.Dispose()"
    )
    return _powershell(script, timeout=30)


def notify(title: str, message: str) -> bool:
    """Best effort through whatever channel this platform has.

    True only when the platform reports that something was actually delivered,
    so a failed toast does not silence the reminder for days.
    """
    try:
        return bool(PLATFORM.notify(title, message))
    except Exception as exc:  # noqa: BLE001 - a notification may never break a run
        log.warning("notification failed: %s", exc)
        return False


def _notification_text(state: State, health: Health, prior: Health | None = None) -> tuple[str, str]:
    title = "MorningDAW is not being kept up to date"
    log_path = LOG_DIR / f"run-{datetime.now():%Y%m%d}.log"
    lines = [
        health.reason,
        f"Installed {state.installed_version or 'unknown'}, "
        f"newest known {state.latest_version or 'unknown'}.",
        f"Log: {log_path}",
    ]
    if prior is not None and not prior.ok and prior.reason != health.reason:
        lines.insert(1, f"Before this run: {prior.reason}.")
    return title, "\n".join(lines)


def maybe_notify(
    state: State,
    code: int,
    allow: bool = True,
    deliver: Any = None,
    prior: Health | None = None,
) -> bool:
    """Notify about an unhealthy run, respecting suppression and reminders.

    `prior` is the health verdict taken before the run changed the counters, so
    a long gap can be mentioned even though this run has already succeeded.

    Returns True when a notification was delivered (and recorded in state).
    """
    if not allow:
        return False
    if _env_flag("MORNINGDAW_NO_NOTIFY"):
        log.info("notifications suppressed by MORNINGDAW_NO_NOTIFY")
        return False

    health = assess_health(state)
    if health.ok:
        return False

    remind_days = _env_int("MORNINGDAW_REMIND_DAYS", DEFAULT_REMIND_DAYS)
    last_at = _parse_iso(state.last_notified_at)
    same_failure = health.fingerprint == state.last_notified_fingerprint
    if same_failure and last_at is not None:
        quiet_until = last_at + timedelta(days=remind_days)
        if datetime.now(UTC).astimezone() < quiet_until:
            log.info("already told about this failure; staying quiet until %s", quiet_until)
            return False

    title, message = _notification_text(state, health, prior)
    deliver = deliver or notify
    try:
        delivered = deliver(title, message)
    except Exception as exc:  # noqa: BLE001 - delivery must not change the outcome
        log.warning("could not deliver the notification: %s", exc)
        return False
    if delivered is False:
        log.warning("notification was not delivered; the next run will try again")
        return False

    state.last_notified_fingerprint = health.fingerprint
    state.last_notified_at = now_iso()
    log.warning("notified: %s", health.reason)
    return True



# --------------------------------------------------------------------------
# logging
# --------------------------------------------------------------------------


def setup_logging(verbose: bool = False, quiet: bool = False) -> None:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s  %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S")
    # Called again by the TUI on every update; drop the previous handlers so
    # lines are not duplicated and file handles do not pile up.
    for handler in list(log.handlers):
        log.removeHandler(handler)
        try:
            handler.close()
        except Exception:  # noqa: BLE001
            pass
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
    """Read the installed copy using this platform's own source of truth."""
    return PLATFORM.read_installed()


def _windows_installed() -> dict[str, str | None]:
    """Read MorningDAW's uninstall entry from the registry."""
    empty = {"version": None, "build": None, "location": None, "uninstall": None}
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


def _client() -> httpx.Client:
    import httpx

    return httpx.Client(
        headers={"User-Agent": USER_AGENT, "Accept": "application/json,text/html,*/*"},
        timeout=httpx.Timeout(60.0, connect=20.0),
        follow_redirects=True,
    )


def _request(client: httpx.Client, method: str, url: str, **kwargs: Any) -> httpx.Response:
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


def _retry_after(response: httpx.Response, default: int) -> int:
    value = response.headers.get("retry-after", "")
    try:
        return max(1, min(60, int(value)))
    except ValueError:
        return default


def _form(fields: dict[str, str]) -> dict[str, Any]:
    """Multipart form fields, matching the web client's FormData."""
    return {"files": {k: (None, v) for k, v in fields.items()}}


def _json_body(response: httpx.Response) -> dict[str, Any]:
    """The backend answers JSON with a text/html content type."""
    text = response.text.strip()
    if not text.startswith("{"):
        raise UpdaterError(f"expected JSON, got {text[:120]!r}")
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise UpdaterError(f"malformed JSON from server: {exc}") from exc


PLATFORM_ALIASES = {
    "windows": ("windows", "win"),
    "linux": ("linux",),
    "macos": ("macos", "mac", "osx", "darwin"),
}


def _platform_aliases(key: str | None = None) -> tuple[str, ...]:
    key = key or PLATFORM_KEY
    aliases = PLATFORM_ALIASES.get(key)
    if not aliases:
        raise UpdaterError(f"there is no platform mapping for {key!r}")
    return aliases


def _matches_platform(entry: dict[str, Any], aliases: tuple[str, ...]) -> bool:
    """Match whole words, so 'win' cannot match 'darwin'."""
    platform = str(entry.get("platform") or entry.get("software_platform") or "").lower()
    name = str(entry.get("name") or entry.get("software_name") or "").lower()
    tokens = set(re.findall(r"[a-z0-9]+", f"{platform} {name}"))
    return any(alias in tokens for alias in aliases)


# --------------------------------------------------------------------------
# feed
# --------------------------------------------------------------------------


def fetch_feed(force: bool = False) -> dict[str, Any]:
    """Public product catalogue. Cached for FEED_TTL unless forced."""
    if not force and FEED_CACHE.exists():
        try:
            cached = json.loads(FEED_CACHE.read_text(encoding="utf-8"))
            fetched = datetime.fromisoformat(cached["_fetched_at"])
            if datetime.now(UTC) - fetched < FEED_TTL:
                return cached
        except (OSError, KeyError, ValueError):
            pass

    with _client() as client:
        response = _request(client, "GET", FEED_URL)
    if response.status_code != 200:
        raise UpdaterError(f"feed returned HTTP {response.status_code}")
    payload = _json_body(response)
    payload["_fetched_at"] = datetime.now(UTC).isoformat()
    APP_DIR.mkdir(parents=True, exist_ok=True)
    FEED_CACHE.write_text(json.dumps(payload), encoding="utf-8")
    return payload


def product_from_feed(feed: dict[str, Any]) -> dict[str, Any]:
    for product in feed.get("data") or []:
        if str(product.get("code", "")).upper() == PRODUCT_CODE:
            return product
    raise UpdaterError(f"product {PRODUCT_CODE} not found in feed")


def feed_item_for_platform(product: dict[str, Any], key: str | None = None) -> dict[str, Any]:
    key = key or PLATFORM_KEY
    aliases = _platform_aliases(key)
    for item in product.get("items") or []:
        if _matches_platform(item, aliases):
            return item
    raise UpdaterError(f"no {key} build in the feed")


def windows_item(product: dict[str, Any]) -> dict[str, Any]:
    return feed_item_for_platform(product, "windows")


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


def latest_release(feed: dict[str, Any], key: str | None = None) -> Release:
    item = feed_item_for_platform(product_from_feed(feed), key)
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


def sign_in(state: State, interactive: bool = True, twofa=None) -> Session:
    """Log in with stored credentials; a provider can answer a 2FA challenge."""
    email = state.email or stored_email()
    password = stored_password()
    if not email or not password:
        raise AuthError("no stored credentials; run `morningdaw-update login` first")

    try:
        session = login(email, password)
    except Needs2FA as challenge:
        if twofa is not None:
            code = twofa(challenge.challenge)
        elif interactive:
            code = _prompt_2fa()
        else:
            raise
        session = login(email, password, totp_code=code, challenge=challenge.challenge)

    if session.user_id:
        state.user_id = session.user_id
    state.email = session.email or email
    return session

def login_and_store(email: str, password: str, code: str | None = None) -> Session:
    """Sign in with credentials from a caller (CLI prompt or the window)."""
    try:
        session = login(email, password)
    except Needs2FA as challenge:
        if not code:
            raise UpdaterError("this account needs a two-factor code") from None
        session = login(email, password, totp_code=code, challenge=challenge.challenge)

    store_credentials(email, password)
    state = State.load()
    state.email = session.email or email
    state.user_id = session.user_id
    state.record("login", user_id=session.user_id)
    state.save()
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


def library_entry_for_platform(
    library: list[dict[str, Any]], key: str | None = None
) -> dict[str, Any]:
    """Pick the entry that belongs to this machine, never another platform's."""
    key = key or PLATFORM_KEY
    aliases = _platform_aliases(key)
    for entry in library:
        if _matches_platform(entry, aliases):
            return entry
    raise UpdaterError(f"no {key} build in the user library")


def newest_version_id(entry: dict[str, Any]) -> int:
    latest = entry.get("latest_version") or {}
    version_id = _as_int(latest.get("id"))
    if version_id is None:
        raise UpdaterError("library entry has no version id")
    return version_id


def download_installer(session: Session, user_id: int, version_id: int, dest: Path, progress=None) -> Path:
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

    try:
        with _client() as client:
            with client.stream("POST", LIBRARY_URL, headers=headers, **_form(fields)) as response:
                if response.status_code != 200:
                    raise UpdaterError(f"download returned HTTP {response.status_code}")
                content_type = response.headers.get("content-type", "").lower()
                if "text/html" in content_type or "application/json" in content_type:
                    response.read()
                    text = response.text.strip()
                    try:
                        body_body = json.loads(text)
                        message = body_body.get("result") or body_body.get("status") or text
                    except json.JSONDecodeError:
                        message = text[:200]
                    raise UpdaterError(f"download refused: {message}")
                total = int(response.headers.get("content-length") or 0) or None
                received = 0
                with partial.open("wb") as handle:
                    for chunk in response.iter_bytes(1024 * 256):
                        handle.write(chunk)
                        received += len(chunk)
                        if progress is not None:
                            progress(received, total)

        size = partial.stat().st_size
        if size < 1024:
            raise UpdaterError(f"downloaded file is suspiciously small ({size} bytes)")
        partial.replace(dest)
    except BaseException:
        # Never leave a half-written download behind for the next attempt to trip over.
        partial.unlink(missing_ok=True)
        raise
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


_CHECKSUM_LINE = re.compile(r"^\s*([0-9a-fA-F]{64})\s+\*?(\S+)\s*$", re.M)


def _named_checksum_pairs(text: str, names: list[str]) -> list[tuple[str, str]]:
    """'<sha256>  <filename>' lines whose filename is actually in the archive."""
    by_basename = {Path(name).name: name for name in names}
    return [
        (digest.lower(), by_basename[Path(candidate).name])
        for digest, candidate in _CHECKSUM_LINE.findall(text)
        if Path(candidate).name in by_basename
    ]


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
                pairs = _named_checksum_pairs(text, names)
                if not pairs:
                    # A loose .txt is only a checksum file if it names the payload
                    # (above) or is clearly named as one; a README with a hash in
                    # it must not fail the install.
                    lowered = name.lower()
                    manifest_name = lowered.endswith((".sha256", ".sha256sum")) or any(
                        word in Path(lowered).name for word in ("sha256", "checksum", "hash")
                    )
                    if not manifest_name:
                        continue
                    match = re.search(r"\b([0-9a-fA-F]{64})\b", text)
                    if not match:
                        continue
                    targets = _checksum_targets(name, names)
                    if not targets:
                        continue
                    pairs = [(match.group(1).lower(), target) for target in targets]

                mismatched = []
                matched = []
                for expected, target in pairs:
                    actual = hashlib.sha256(archive.read(target)).hexdigest()
                    if actual == expected:
                        matched.append(target)
                    else:
                        mismatched.append(target)
                if mismatched:
                    result["checksum_ok"] = False
                    result["notes"].append(f"{name} does not match {', '.join(mismatched)}")
                    return result
                if matched:
                    result["checksum_ok"] = True
                    for target in matched:
                        result["notes"].append(f"{target} matches {name}")
                    return result
    except zipfile.BadZipFile as exc:
        raise UpdaterError(f"not a valid zip: {exc}") from exc
    return result

def _checksum_targets(checksum_name: str, names: list[str]) -> list[str]:
    """What a checksum file describes: its own stem, else any payload-shaped entry.

    Linux payloads are tar.xz, macOS payloads are .pkg; matching only .exe and
    .zip made every non-Windows download fail verification.
    """
    for suffix in (".sha256sum", ".sha256", ".txt"):
        if checksum_name.lower().endswith(suffix):
            stem = checksum_name[: -len(suffix)]
            if stem in names:
                return [stem]
            break
    return [
        n
        for n in names
        if n.lower().endswith((".exe", ".zip", ".tar.xz", ".tar.gz", ".pkg", ".dmg"))
    ]


# --------------------------------------------------------------------------
# install
# --------------------------------------------------------------------------


def is_running() -> bool:
    return PLATFORM.is_running()


def is_admin() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def _windows_running() -> bool:
    try:
        output = subprocess.run(
            ["tasklist", "/FI", "IMAGENAME eq MorningDaw.exe", "/NH"],
            capture_output=True,
            text=True,
            timeout=20,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return "morningdaw.exe" in output.lower()


def _version_from_text(text: str) -> str | None:
    match = re.search(r"\bv?(\d+\.\d+(?:\.\d+)?)\b", text)
    return match.group(1) if match else None


def _binary_version(binary: Path) -> str | None:
    """Ask an installed binary what version it is; None when it will not say."""
    try:
        result = subprocess.run(
            [str(binary), "--version"], capture_output=True, text=True, timeout=15
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return _version_from_text(f"{result.stdout}\n{result.stderr}")


INNO_PARAMS = "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /SP-"


class Platform:
    """The things that differ between operating systems, and nothing else."""

    key = "unknown"

    def read_installed(self) -> dict[str, str | None]:
        raise UpdaterError(f"MorningDAW updates are not supported on {self.key} yet")

    def is_running(self) -> bool:
        return False

    def apply_payload(self, work: Path, timeout: int) -> None:
        raise UpdaterError(f"installing is not supported on {self.key} yet")

    def register_schedule(
        self,
        at: str,
        *,
        logon_trigger: bool = True,
        logon_type: str = "interactive",
    ) -> None:
        raise UpdaterError(f"the daily task is not implemented for {self.key}")

    def remove_schedule(self) -> None:
        raise UpdaterError(f"the daily task is not implemented for {self.key}")

    def notify(self, title: str, message: str) -> bool:
        log.info("%s: %s", title, message.replace("\n", " | "))
        return True


class WindowsPlatform(Platform):
    key = "windows"

    def read_installed(self) -> dict[str, str | None]:
        return _windows_installed()

    def is_running(self) -> bool:
        return _windows_running()

    def apply_payload(self, work: Path, timeout: int) -> None:
        installer = find_installer(work)
        log.info("running installer %s", installer.name)
        _run_installer(installer, INNO_PARAMS, timeout)

    def register_schedule(
        self,
        at: str,
        *,
        logon_trigger: bool = True,
        logon_type: str = "interactive",
    ) -> None:
        _write_wrapper()
        script = _windows_task_script(
            at, logon_trigger=logon_trigger, logon_type=logon_type
        )
        if not is_admin():
            print("Registering an elevated task; accept the UAC prompt if it appears.")
        _run_powershell(script)
        when = f"Daily task registered for {at}"
        when += ", plus a logon trigger" if logon_trigger else ""
        if logon_type.lower() == "s4u":
            when += " (runs whether or not you are logged on; desktop notifications are unavailable)"
        print(f"{when}.")

    def remove_schedule(self) -> None:
        _run_powershell(
            f"Unregister-ScheduledTask -TaskName '{TASK_NAME}' -Confirm:$false -ErrorAction SilentlyContinue"
        )
        print("Scheduled task removed.")

    def notify(self, title: str, message: str) -> bool:
        delivered = False
        for channel in (_notify_event_log, _notify_toast):
            try:
                if channel(title, message):
                    delivered = True
            except Exception as exc:  # noqa: BLE001 - a notification may never break a run
                log.warning("%s failed: %s", channel.__name__, exc)
        return delivered


class LinuxPlatform(Platform):
    """Portable directory install, systemd user timer, notify-send."""

    key = "linux"
    binary_name = "morningdaw"
    unit_name = "morningdaw-update"

    def app_root(self) -> Path:
        override = os.environ.get("MORNINGDAW_APP_DIR")
        return Path(override) if override else Path.home() / "Applications" / "MorningDAW"

    def read_installed(self) -> dict[str, str | None]:
        app = self.app_root() / "app"
        binary = app / self.binary_name
        empty = {"version": None, "build": None, "location": None, "uninstall": None}
        if not binary.exists():
            return empty
        uninstall = app / "uninstall.sh"
        return {
            "version": _binary_version(binary),
            "build": None,
            "location": str(self.app_root()),
            "uninstall": str(uninstall) if uninstall.exists() else None,
        }

    def is_running(self) -> bool:
        try:
            result = subprocess.run(
                ["pgrep", "-x", self.binary_name], capture_output=True, timeout=10
            )
        except (OSError, subprocess.SubprocessError):
            return False
        return result.returncode == 0

    def apply_payload(self, work: Path, timeout: int) -> None:
        archives = sorted(p for p in work.rglob("*.tar.xz") if p.is_file())
        if len(archives) != 1:
            raise UpdaterError(f"expected one .tar.xz payload, found {len(archives)}")
        target = self.app_root()
        staging = target.parent / f".{target.name}.new"
        previous = target.parent / f".{target.name}.old"
        shutil.rmtree(staging, ignore_errors=True)
        staging.mkdir(parents=True)
        swapped = False
        try:
            with tarfile.open(archives[0]) as archive:
                try:
                    archive.extractall(staging, filter="data")
                except TypeError:  # Python < 3.12
                    archive.extractall(staging)
            binaries = [p for p in staging.rglob(self.binary_name) if p.parent.name == "app"]
            if not binaries:
                raise UpdaterError("the archive does not contain app/morningdaw")
            payload = binaries[0].parent.parent
            shutil.rmtree(previous, ignore_errors=True)
            if target.exists():
                target.rename(previous)
            try:
                payload.rename(target)
            except Exception:
                # Put the old install back before the staging copy is removed.
                if previous.exists() and not target.exists():
                    previous.rename(target)
                raise
            swapped = True
        finally:
            shutil.rmtree(staging, ignore_errors=True)
            if swapped:
                shutil.rmtree(previous, ignore_errors=True)
        binary = target / "app" / self.binary_name
        binary.chmod(binary.stat().st_mode | 0o755)
        self._link(binary)

    def _link(self, binary: Path) -> None:
        link = Path.home() / ".local" / "bin" / self.binary_name
        link.parent.mkdir(parents=True, exist_ok=True)
        if link.is_symlink() or link.exists():
            link.unlink()
        link.symlink_to(binary)

    def register_schedule(
        self,
        at: str,
        *,
        logon_trigger: bool = True,
        logon_type: str = "interactive",
    ) -> None:
        # systemd user timers have no logon concept; the timer is persistent and
        # starts with the user manager, so both options are accepted and ignored.
        hour, minute = at.split(":")
        unit_dir = Path.home() / ".config" / "systemd" / "user"
        unit_dir.mkdir(parents=True, exist_ok=True)
        service = unit_dir / f"{self.unit_name}.service"
        timer = unit_dir / f"{self.unit_name}.timer"
        service.write_text(
            "[Unit]\n"
            f"Description={TASK_NAME}\n\n"
            "[Service]\n"
            "Type=oneshot\n"
            f'ExecStart=/usr/bin/env uv run --script "{Path(__file__).resolve()}" run --quiet\n',
            encoding="utf-8",
        )
        timer.write_text(
            "[Unit]\n"
            f"Description={TASK_NAME}\n\n"
            "[Timer]\n"
            f"OnCalendar=*-*-* {hour}:{minute}:00\n"
            "Persistent=true\n\n"
            "[Install]\n"
            "WantedBy=timers.target\n",
            encoding="utf-8",
        )
        _run(["systemctl", "--user", "daemon-reload"])
        _run(["systemctl", "--user", "enable", "--now", f"{self.unit_name}.timer"])
        print(f"Daily task registered for {at} (systemd user timer).")

    def remove_schedule(self) -> None:
        _run(["systemctl", "--user", "disable", "--now", f"{self.unit_name}.timer"], check=False)
        unit_dir = Path.home() / ".config" / "systemd" / "user"
        for name in (f"{self.unit_name}.service", f"{self.unit_name}.timer"):
            (unit_dir / name).unlink(missing_ok=True)
        _run(["systemctl", "--user", "daemon-reload"], check=False)
        print("Scheduled task removed.")

    def notify(self, title: str, message: str) -> bool:
        try:
            result = subprocess.run(
                ["notify-send", title, message], capture_output=True, timeout=15
            )
        except (OSError, subprocess.SubprocessError) as exc:
            log.warning("notify-send unavailable: %s", exc)
            return False
        if result.returncode != 0:
            log.warning("notify-send exited %s", result.returncode)
            return False
        return True


def _run(command: list[str], check: bool = True) -> None:
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as exc:
        raise UpdaterError(f"{command[0]} failed: {exc}") from exc
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip().splitlines()
        raise UpdaterError(
            f"{' '.join(command)} failed: {detail[-1] if detail else result.returncode}"
        )


class UnsupportedPlatform(Platform):
    """A platform with no implementation; its refusals name the platform."""

    def __init__(self, key: str) -> None:
        self.key = key


PLATFORM: Platform = (
    WindowsPlatform()
    if PLATFORM_KEY == "windows"
    else LinuxPlatform()
    if PLATFORM_KEY == "linux"
    else UnsupportedPlatform(PLATFORM_KEY)
)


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
        PLATFORM.apply_payload(work, INSTALL_TIMEOUT)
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


def _installer_failure(status: int) -> str:
    reason = INSTALLER_STATUS_TEXT.get(status)
    return f"installer exited with status {status}" + (f" ({reason})" if reason else "")


def _run_installer(installer: Path, params: str, timeout: int = INSTALL_TIMEOUT) -> int:
    """Run the installer and fail loudly unless it reports success."""
    status = _installer_status(installer, params, timeout)
    if status != 0:
        raise UpdaterError(_installer_failure(status))
    return status


def _installer_status(installer: Path, params: str, timeout: int) -> int:
    """Return the installer's exit status, raising when it cannot be known."""
    if is_admin():
        try:
            completed = subprocess.run([str(installer), *params.split()], timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise UpdaterError(f"installer did not finish within {timeout}s") from exc
        except OSError as exc:
            raise UpdaterError(f"could not start the installer: {exc}") from exc
        return int(completed.returncode)

    spec = json.dumps({"path": str(installer), "args": params, "dir": str(installer.parent)})
    script = (
        f"$spec = {_ps_text(spec)} | ConvertFrom-Json; "
        "try { "
        "$p = Start-Process -FilePath $spec.path -ArgumentList $spec.args "
        "-WorkingDirectory $spec.dir -Verb RunAs -Wait -PassThru -ErrorAction Stop; "
        "[pscustomobject]@{ ok = $true; code = $p.ExitCode } | ConvertTo-Json -Compress "
        "} catch { "
        "[pscustomobject]@{ ok = $false; error = $_.Exception.Message } | ConvertTo-Json -Compress "
        "}"
    )
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0
    try:
        completed = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            timeout=timeout,
            creationflags=flags,
        )
    except subprocess.TimeoutExpired as exc:
        raise UpdaterError(f"installer did not finish within {timeout}s") from exc
    except OSError as exc:
        raise UpdaterError(f"could not ask for elevation: {exc}") from exc

    outcome = _parse_installer_outcome(completed.stdout)
    if not outcome.get("ok"):
        reason = str(outcome.get("error") or "no detail from the elevation prompt")
        raise UpdaterError(f"elevation was refused or failed: {reason}")
    return int(outcome.get("code") or 0)


def _parse_installer_outcome(stdout: str) -> dict[str, Any]:
    text = (stdout or "").strip()
    if not text:
        raise UpdaterError("could not determine the installer's outcome: no output")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        raise UpdaterError(
            f"could not determine the installer's outcome: {text.splitlines()[0][:200]}"
        ) from None
    if not isinstance(data, dict):
        raise UpdaterError("could not determine the installer's outcome")
    return data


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


_PLATFORM_ZIP_LABELS = {"windows": "Windows", "linux": "Linux", "macos": "macOS"}


def save_zip_name(
    version: str, build: str | None, filename: str | None = None, platform: str | None = None
) -> Path:
    """Prefer the server's filename; fall back to a predictable one for this platform."""
    if filename and filename.lower().endswith(".zip"):
        safe = re.sub(r"[^A-Za-z0-9._-]+", "-", filename)
        return INSTALLER_DIR / safe
    suffix = f"-build{build}" if build else ""
    key = platform or PLATFORM_KEY
    label = _PLATFORM_ZIP_LABELS.get(key, key.title())
    return INSTALLER_DIR / f"MorningDAW-{version}{suffix}-{label}.zip"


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
    return run_update(
        State.load(),
        force=args.force,
        dry_run=args.dry_run,
        interactive=args.interactive,
        no_notify=getattr(args, "no_notify", False),
    )


def run_update(
    state: State,
    *,
    force: bool = False,
    dry_run: bool = False,
    interactive: bool = True,
    no_notify: bool = False,
    twofa=None,
    progress=None,
) -> int:
    """The whole update pipeline, shared by the CLI and the window."""
    prior = assess_health(state)
    try:
        code = _run_attempt(
            state,
            force=force,
            dry_run=dry_run,
            interactive=interactive,
            twofa=twofa,
            progress=progress,
        )
    except Needs2FA:
        state.last_error = "2FA code required"
        state.record("needs_2fa")
        log.error("login needs a 2FA code; run `morningdaw-update login`")
        code = EXIT_NEEDS_2FA
    except UpdaterError as exc:
        state.last_error = str(exc)
        state.record("error", message=str(exc))
        log.error("%s", exc)
        code = EXIT_ERROR
    except Exception as exc:  # noqa: BLE001 - a crash must still be recorded and reported
        state.last_error = f"{type(exc).__name__}: {exc}"
        state.record("error", message=state.last_error)
        log.exception("unexpected failure")
        code = EXIT_ERROR

    if not dry_run:
        record_outcome(state, code)
        if maybe_notify(state, code, allow=not no_notify, prior=prior):
            state.record("notified", reason=state.last_error or "unhealthy")
    state.save()
    return code


def _run_attempt(
    state: State,
    *,
    force: bool = False,
    dry_run: bool = False,
    interactive: bool = True,
    twofa=None,
    progress=None,
) -> int:
    installed = read_installed()
    state.installed_version = installed["version"]
    state.installed_build = installed["build"]
    state.install_location = installed["location"]

    release = latest_release(fetch_feed(force=force))
    state.latest_version = release.version
    state.latest_build = release.build
    state.last_check = now_iso()

    if not version_newer(release.version, installed["version"]):
        log.info("up to date (%s)", installed["version"] or "unknown")
        state.last_error = None
        state.last_run = now_iso()
        return EXIT_OK

    log.info("update available: %s -> %s", installed["version"], release.display)
    if dry_run:
        log.info("dry run: would sign in and download %s", release.version)
        return EXIT_UPDATED

    session = sign_in(state, interactive=interactive, twofa=twofa)
    if not state.user_id:
        raise AuthError("no user id; run `morningdaw-update login` first")

    library = fetch_library(session, state.user_id)
    entry = library_entry_for_platform(library)
    version_id = newest_version_id(entry)
    library_version = entry.get("latest_version") or {}
    library_filename = str(library_version.get("filename") or "")
    library_label = str(library_version.get("version_label") or release.version)
    log.info("library version %s (id %s)", library_label, version_id)

    if not version_newer(library_label, installed["version"]):
        # The public feed can be ahead of the account's library; never
        # re-download the same build, and never downgrade.
        log.info(
            "the library's newest build (%s) is not newer than the installed %s; nothing to do",
            library_label,
            installed["version"] or "unknown",
        )
        state.latest_version = library_label
        state.last_error = None
        state.last_run = now_iso()
        return EXIT_OK

    build = build_from_filename(library_filename) or release.build
    state.latest_build = build
    state.latest_version = library_label
    target = save_zip_name(library_label, build, library_filename)

    download_installer(session, state.user_id, version_id, target, progress=progress)
    verify = verify_zip(target)
    state.latest_zip = str(target)
    state.record("downloaded", version=library_label, sha256=verify["sha256"])

    if verify["checksum_ok"] is False:
        raise UpdaterError("checksum mismatch; refusing to install")

    code = install_zip(target, state, force=force)
    prune_installers()
    state.last_error = None
    state.last_run = now_iso()
    return code


def cmd_install(args: argparse.Namespace) -> int:
    state = State.load()
    zip_path = Path(args.zip) if args.zip else (
        Path(state.latest_zip) if state.latest_zip else None
    )
    if not zip_path or not zip_path.exists():
        raise UpdaterError("no zip to install; run `run` first or pass --zip")
    verify = verify_zip(zip_path)
    log.info("zip sha256 %s", verify["sha256"])
    code = install_zip(zip_path, state, force=args.force)
    record_outcome(state, code)
    state.save()
    return code



def _zip_version(name: str) -> str | None:
    match = re.search(r"MorningDAW-(\d+(?:\.\d+)+)", name)
    return match.group(1) if match else None


def _rollback_matches(zips: list[Path], wanted: str) -> list[Path]:
    """Zips whose version matches the wanted one, by version component.

    "1.8" matches 1.8.0 and 1.8.1 (caller reports the ambiguity), "1.8.1" matches
    only itself, and a name without a version never matches anything.
    """
    parts = version_tuple(wanted)
    if not parts:
        raise UpdaterError(f"--version must look like 1.8.1, got {wanted!r}")
    return [
        z for z in zips if version_tuple(_zip_version(z.name) or "")[: len(parts)] == parts
    ]

def cmd_rollback(args: argparse.Namespace) -> int:
    if not INSTALLER_DIR.exists():
        raise UpdaterError("no kept installers")
    zips = sorted(INSTALLER_DIR.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not zips:
        raise UpdaterError("no kept installers")

    state = State.load()
    wanted = (args.version or "").strip()
    if wanted.lower() in ("", "latest", "newest"):
        target = zips[0]
        kept = _zip_version(target.name)
        known = state.latest_version
        if kept and known and version_newer(known, kept):
            raise UpdaterError(
                f"the newest kept installer is {kept} but {known} is available; "
                "run `run` to fetch it, or pass --version to roll back deliberately"
            )
    else:
        matches = _rollback_matches(zips, wanted)
        if not matches:
            kept_names = ", ".join(z.name for z in zips)
            raise UpdaterError(f"no kept installer matches {wanted!r}; kept: {kept_names}")
        if len(matches) > 1:
            names = ", ".join(z.name for z in matches)
            raise UpdaterError(f"{wanted!r} is ambiguous; be more specific: {names}")
        target = matches[0]

    print(f"Rolling back with {target.name}")
    code = install_zip(target, state, force=True)
    record_outcome(state, code)
    state.save()
    return code


def cmd_status(args: argparse.Namespace) -> int:
    state = State.load()
    installed = read_installed()
    health = assess_health(state)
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
    table.add_row("health", f"{health.verdict} — {health.reason}")
    table.add_row("last success", state.last_success or "never")
    table.add_row("failed runs", str(state.consecutive_failures))
    table.add_row("state file", str(STATE_FILE))
    Console().print(table)
    return EXIT_OK


def cmd_schedule(args: argparse.Namespace) -> int:
    if args.remove:
        PLATFORM.remove_schedule()
        return EXIT_OK

    try:
        hour, minute = args.time.split(":")
    except ValueError:
        raise UpdaterError(f"--time must be HH:MM in 24-hour form, got {args.time!r}") from None
    if not (hour.isdigit() and minute.isdigit() and 0 <= int(hour) <= 23 and 0 <= int(minute) <= 59):
        raise UpdaterError(f"--time must be HH:MM in 24-hour form, got {args.time!r}")

    PLATFORM.register_schedule(
        args.time,
        logon_trigger=args.logon,
        logon_type="S4U" if args.s4u else "Interactive",
    )
    return EXIT_OK


def _windows_task_script(
    at: str,
    *,
    logon_trigger: bool = True,
    logon_type: str = "Interactive",
) -> str:
    """PowerShell that registers (or replaces) the Scheduled Task.

    Broken out from the platform class so the trigger and principal choices can
    be asserted in tests without touching the machine.
    """
    hour, minute = at.split(":")
    triggers = f'@((New-ScheduledTaskTrigger -Daily -At "{hour}:{minute}")'
    if logon_trigger:
        triggers += ', (New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\\$env:USERNAME")'
    triggers += ")"
    return (
        f"$action = New-ScheduledTaskAction -Execute '{RUN_WRAPPER}' "
        f"-Argument 'run --quiet' -WorkingDirectory '{Path(__file__).parent}'; "
        f"$triggers = {triggers}; "
        f"$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable "
        f"-DontStopIfGoingOnBatteries -AllowStartIfOnBatteries "
        f"-ExecutionTimeLimit (New-TimeSpan -Hours 1); "
        f"$principal = New-ScheduledTaskPrincipal -UserId \"$env:USERDOMAIN\\$env:USERNAME\" "
        f"-RunLevel Highest -LogonType {logon_type}; "
        f"Register-ScheduledTask -TaskName '{TASK_NAME}' -Action $action -Trigger $triggers "
        f"-Settings $settings -Principal $principal -Force | Out-Null"
    )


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
    """Run a PowerShell snippet, elevating through gsudo when needed.

    Registering a task with -RunLevel Highest needs an elevated token. Rather
    than making the caller remember, retry through gsudo when the plain attempt
    is refused for permissions. gsudo stays attached, so output and the exit
    code still come back.
    """
    args = ["powershell", "-NoProfile", "-NonInteractive", "-Command", script]
    commands: list[list[str]] = [args]  # try unprivileged first; most calls need none
    if not is_admin():
        gsudo = shutil.which("gsudo")
        if gsudo:
            commands.append([gsudo, *args])

    failure: subprocess.CompletedProcess[str] | None = None
    for command in commands:
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=180)
        except subprocess.TimeoutExpired:
            raise UpdaterError(
                "PowerShell timed out. If a UAC prompt is waiting, accept it and retry."
            ) from None
        if result.returncode == 0:
            return
        failure = result
        detail = (result.stderr or "") + (result.stdout or "")
        if "Access is denied" not in detail and "PermissionDenied" not in detail:
            break

    message = ((failure.stderr or failure.stdout) if failure else "").strip()
    if "Access is denied" in message or "PermissionDenied" in message:
        raise UpdaterError(
            "elevation was refused. Accept the UAC prompt, or run from an elevated shell."
        )
    raise UpdaterError(f"powershell failed: {message}")


def cmd_tui(args: argparse.Namespace) -> int:
    from morningdaw_tui import run_tui

    return run_tui()


def cmd_gui(args: argparse.Namespace) -> int:
    from morningdaw_gui import main as gui_main

    return gui_main(["--selftest"] if args.selftest else [])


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
    p.add_argument("--no-notify", action="store_true", help="do not notify about an unhealthy run")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("install", help="install a downloaded zip")
    p.add_argument("--zip")
    p.add_argument("--force", action="store_true", help="install even if the DAW is running")
    p.set_defaults(func=cmd_install)

    p = sub.add_parser("rollback", help="reinstall a kept zip")
    p.add_argument("--version", help="version to reinstall, or 'latest' (the default)")
    p.set_defaults(func=cmd_rollback)

    p = sub.add_parser("status", help="show state")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("schedule", help="register or remove the daily task")
    p.add_argument("--time", default="03:00", help="HH:MM, default 03:00")
    p.add_argument(
        "--no-logon",
        dest="logon",
        action="store_false",
        help="daily trigger only; skip the catch-up run at logon",
    )
    p.add_argument(
        "--s4u",
        action="store_true",
        help="run whether or not the user is logged on "
        "(no desktop, no network credentials)",
    )
    p.add_argument("--remove", action="store_true")
    p.set_defaults(func=cmd_schedule)

    p = sub.add_parser("tui", help="interactive terminal UI")
    p.set_defaults(func=cmd_tui)

    p = sub.add_parser("gui", help="open the desktop window: status, check, changelog and actions")
    p.add_argument("--selftest", action="store_true", help="print one status reading and exit")
    p.set_defaults(func=cmd_gui)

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
    except Exception as exc:  # noqa: BLE001 - a traceback is not an exit code
        log.exception("unexpected failure: %s", exc)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())
