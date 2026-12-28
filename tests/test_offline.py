"""Offline checks for morningdaw-update. No network, no credentials.

Run with:  python tests/test_offline.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import morningdaw_update as m  # noqa: E402

FEED = {
    "status": "OK",
    "result": "",
    "data": [
        {
            "id": 33,
            "code": "MORNINGDAW",
            "name": "MorningDAW",
            "items": [
                {
                    "software_id": 13,
                    "software_platform": "windows",
                    "software_format": "vst,clap",
                    "latest_version": {
                        "version_label": "1.7.7",
                        "version_sort": 179,
                        "description": "**Arrangement**\n* Fixed things.",
                    },
                },
                {
                    "software_id": 15,
                    "software_platform": "linux",
                    "latest_version": {
                        "version_label": "1.7.7",
                        "version_sort": 179,
                        "description": "**Arrangement**\n* Fixed things.",
                    },
                },
            ],
        }
    ],
}

LOGIN_OK = {
    "status": "OK",
    "data": {"Id": 12345, "UserType": 1, "Email": "someone@example.com"},
    "userSession": {"data": {"GUID": "00000000-0000-4000-8000-000000000000"}},
}

LOGIN_2FA = {"status": "NEEDS_2FA", "data": {"challenge": "abc123"}}

LIBRARY = [
    {
        "software_id": 15,
        "name": "MorningDAW (Linux)",
        "platform": "linux",
        "latest_version": {"id": 295, "version_label": "1.7.7", "filename": "x-linux.zip"},
    },
    {
        "software_id": 13,
        "name": "MorningDAW (WIN)",
        "platform": "windows",
        "latest_version": {
            "id": 294,
            "version_label": "1.7.7",
            "filename": "MorningDAW-1.7.7-build-3621054-Windows-x64.zip",
            "portable_filename": "MorningDAW-1.7.7-build-3621054-Windows-x64-portable.zip",
        },
    },
]


def test_versions() -> None:
    assert m.version_newer("1.7.7", "1.7.5")
    assert not m.version_newer("1.7.5", "1.7.5")
    assert m.version_newer("1.7.10", "1.7.9")
    assert m.version_newer("2.0", "1.9.9")
    assert not m.version_newer(None, "1.0")
    assert m.version_newer("1.7.7", None)


def test_build_from_filename() -> None:
    assert m.build_from_filename("MorningDAW-1.7.7-build-3621054-Windows-x64.zip") == "3621054"
    assert m.build_from_filename("MorningDAW-1.7.7-Windows-x64.zip") is None
    assert m.build_from_filename(None) is None


def test_feed_parsing() -> None:
    product = m.product_from_feed(FEED)
    assert product["code"] == "MORNINGDAW"
    release = m.latest_release(FEED)
    assert release.version == "1.7.7"
    assert release.build is None  # the public feed carries no filename
    assert "Fixed things" in release.notes


def test_login_parsing() -> None:
    session = m._session_from_body(LOGIN_OK)
    assert session is not None
    assert session.token == "00000000-0000-4000-8000-000000000000"
    assert session.user_id == 12345
    assert session.email == "someone@example.com"

def test_sign_in_answers_twofa_through_a_provider() -> None:
    calls = {"codes": [], "logins": 0}
    session = m.Session(token="t", user_id=42, email="a@example.com")

    def fake_login(email, password, totp_code=None, challenge=None):
        calls["logins"] += 1
        if totp_code is None:
            raise m.Needs2FA("challenge-1")
        calls["codes"].append((challenge, totp_code))
        return session

    with patched(login=fake_login, stored_email=lambda: "a@example.com", stored_password=lambda: "pw"):
        state = m.State()
        result = m.sign_in(state, twofa=lambda challenge: "123456")

    assert calls["logins"] == 2
    assert calls["codes"] == [("challenge-1", "123456")]
    assert result is session
    assert state.user_id == 42


def test_sign_in_without_a_provider_cannot_answer_twofa() -> None:
    def fake_login(email, password, totp_code=None, challenge=None):
        raise m.Needs2FA("challenge-1")

    with patched(login=fake_login, stored_email=lambda: "a@example.com", stored_password=lambda: "pw"):
        try:
            m.sign_in(m.State(), interactive=False)
        except m.Needs2FA:
            pass
        else:
            raise AssertionError("an unanswered 2FA challenge was swallowed")


class _FakeResponse:
    def __init__(self, chunks, headers):
        self.status_code = 200
        self.headers = headers
        self.text = ""
        self._chunks = chunks

    def iter_bytes(self, size):
        yield from self._chunks

    def read(self):
        return b""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class _FakeClient:
    def __init__(self, response):
        self._response = response

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def stream(self, *args, **kwargs):
        return self._response


def test_download_reports_progress_in_bytes() -> None:
    chunks = [b"x" * (256 * 1024), b"y" * 1024]
    headers = {"content-type": "application/zip", "content-length": str(sum(map(len, chunks)))}
    seen: list[tuple[int, int | None]] = []
    session = m.Session(token="t", user_id=1)

    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "build.zip"
        with patched(_client=lambda: _FakeClient(_FakeResponse(chunks, headers))):
            m.download_installer(session, 1, 294, dest, progress=lambda done, total: seen.append((done, total)))

    assert seen[0] == (len(chunks[0]), sum(map(len, chunks)))
    assert seen[-1][0] == sum(map(len, chunks))
    assert seen[-1][1] == sum(map(len, chunks))


class _FailingResponse(_FakeResponse):
    def __init__(self, headers):
        super().__init__([], headers)

    def iter_bytes(self, size):
        yield b"x" * 4096
        raise OSError("connection reset")


def test_failed_download_removes_the_part_file() -> None:
    session = m.Session(token="t", user_id=1)
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "build.zip"
        with patched(
            _client=lambda: _FakeClient(_FailingResponse({"content-type": "application/zip"}))
        ):
            try:
                m.download_installer(session, 1, 294, dest)
            except OSError:
                pass
            else:
                raise AssertionError("a broken download was accepted")
        assert not dest.exists()
        assert not (Path(tmp) / "build.zip.part").exists()


def test_2fa_shape() -> None:
    assert LOGIN_2FA["status"] == "NEEDS_2FA"
    assert LOGIN_2FA["data"]["challenge"] == "abc123"


def test_library_parsing() -> None:
    entry = m.library_entry_for_platform(LIBRARY, "windows")
    assert entry["software_id"] == 13
    assert m.newest_version_id(entry) == 294


def test_zip_name() -> None:
    path = m.save_zip_name(
        "1.7.7", "3621054", "MorningDAW-1.7.7-build-3621054-Windows-x64.zip"
    )
    assert path.name == "MorningDAW-1.7.7-build-3621054-Windows-x64.zip"
    fallback = m.save_zip_name("1.7.7", "3621054", None, platform="windows")
    assert fallback.name == "MorningDAW-1.7.7-build3621054-Windows.zip"
    assert (
        m.save_zip_name("1.7.7", "3621054", None, platform="linux").name
        == "MorningDAW-1.7.7-build3621054-Linux.zip"
    )
    assert (
        m.save_zip_name("1.7.7", None, None, platform="macos").name
        == "MorningDAW-1.7.7-macOS.zip"
    )

def test_rollback_matches_by_version_not_substring() -> None:
    with app_dir() as tmp:
        installers = tmp / "installers"
        installers.mkdir()
        older = time.time() - 200
        # oldest first, so the newest by mtime is 1.8.1
        for index, name in enumerate(
            (
                "MorningDAW-1.7.7-build-7-Windows-x64.zip",
                "MorningDAW-1.8.0-build-8-Windows-x64.zip",
                "MorningDAW-1.8.1-build-9-Windows-x64.zip",
            )
        ):
            path = installers / name
            path.write_bytes(b"PK")
            os.utime(path, (older + index, older + index))

        seen: list[str] = []

        def fake_install_zip(path, state, force=False):
            seen.append(Path(path).name)
            return m.EXIT_UPDATED

        def rollback(*argv):
            return m.cmd_rollback(m.build_parser().parse_args(["rollback", *argv]))

        with patched(INSTALLER_DIR=installers, install_zip=fake_install_zip):
            # exact version
            assert rollback("--version", "1.8.0") == m.EXIT_UPDATED
            assert seen[-1] == "MorningDAW-1.8.0-build-8-Windows-x64.zip"

            # a range with one hit is fine
            assert rollback("--version", "1.7") == m.EXIT_UPDATED
            assert seen[-1] == "MorningDAW-1.7.7-build-7-Windows-x64.zip"

            # a range with two hits refuses instead of guessing
            try:
                rollback("--version", "1.8")
            except m.UpdaterError as exc:
                assert "ambiguous" in str(exc)
                assert "1.8.0" in str(exc) and "1.8.1" in str(exc)
            else:
                raise AssertionError("an ambiguous version picked one silently")

            # an absent version refuses
            try:
                rollback("--version", "1.9.9")
            except m.UpdaterError as exc:
                assert "no kept installer matches" in str(exc)
            else:
                raise AssertionError("an absent version rolled back to something else")

            # no argument and the explicit keyword both mean newest
            assert rollback() == m.EXIT_UPDATED
            assert seen[-1] == "MorningDAW-1.8.1-build-9-Windows-x64.zip"
            assert rollback("--version", "latest") == m.EXIT_UPDATED
            assert seen[-1] == "MorningDAW-1.8.1-build-9-Windows-x64.zip"

            # nonsense is rejected rather than matching everything
            try:
                rollback("--version", "banana")
            except m.UpdaterError as exc:
                assert "must look like" in str(exc)
            else:
                raise AssertionError("a non-version string was accepted")

def test_rollback_refuses_a_stale_newest() -> None:
    with app_dir() as tmp:
        installers = tmp / "installers"
        installers.mkdir()
        newest = installers / "MorningDAW-1.8.1-build-9-Windows-x64.zip"
        older = installers / "MorningDAW-1.7.7-build-7-Windows-x64.zip"
        newest.write_bytes(b"PK")
        older.write_bytes(b"PK")
        os.utime(older, (time.time() - 200, time.time() - 200))

        seen: list[str] = []

        def fake_install_zip(path, state, force=False):
            seen.append(Path(path).name)
            return m.EXIT_UPDATED

        m.State(latest_version="1.9.0").save()
        with patched(INSTALLER_DIR=installers, install_zip=fake_install_zip):
            # implicit newest is behind the published build: refuse
            try:
                m.cmd_rollback(m.build_parser().parse_args(["rollback"]))
            except m.UpdaterError as exc:
                assert "1.8.1" in str(exc) and "1.9.0" in str(exc)
            else:
                raise AssertionError("a stale newest was rolled back to silently")

            # naming an older build is a deliberate choice and stays allowed
            assert m.cmd_rollback(
                m.build_parser().parse_args(["rollback", "--version", "1.7.7"])
            ) == m.EXIT_UPDATED
            assert seen == ["MorningDAW-1.7.7-build-7-Windows-x64.zip"]

            # once the kept newest is the known latest, the implicit path works
            m.State(latest_version="1.8.1").save()
            assert m.cmd_rollback(
                m.build_parser().parse_args(["rollback", "--version", "latest"])
            ) == m.EXIT_UPDATED
            assert seen[-1] == "MorningDAW-1.8.1-build-9-Windows-x64.zip"

def test_verify_zip_checks_a_tar_xz_payload() -> None:
    import hashlib as _hashlib

    payload = b"pretend tar.xz bytes"
    digest = _hashlib.sha256(payload).hexdigest()
    name = "MorningDAW-1.9.0-Linux-x86_64.tar.xz"
    with tempfile.TemporaryDirectory() as tmp:
        good = Path(tmp) / "linux.zip"
        with zipfile.ZipFile(good, "w") as z:
            z.writestr(name, payload)
            z.writestr(name + ".sha256", digest + "\n")
        assert m.verify_zip(good)["checksum_ok"] is True

        bad = Path(tmp) / "bad.zip"
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr(name, b"different bytes")
            z.writestr(name + ".sha256", digest + "\n")
        assert m.verify_zip(bad)["checksum_ok"] is False


# --- run-health (add-failure-notification) -------------------------------

import contextlib  # noqa: E402
import logging  # noqa: E402
import os  # noqa: E402
import tarfile  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
from datetime import UTC, datetime, timedelta  # noqa: E402


@contextlib.contextmanager
def app_dir():
    """Point the engine's state file and log directory at a temp directory."""
    old_state, old_log = m.STATE_FILE, m.LOG_DIR
    with tempfile.TemporaryDirectory() as tmp:
        m.STATE_FILE = Path(tmp) / "state.json"
        m.LOG_DIR = Path(tmp) / "logs"
        try:
            yield Path(tmp)
        finally:
            # setup_logging() opens a file handler; Windows will not delete the
            # directory until it is closed.
            for handler in list(m.log.handlers):
                if isinstance(handler, logging.FileHandler):
                    m.log.removeHandler(handler)
                    handler.close()
            m.STATE_FILE, m.LOG_DIR = old_state, old_log


@contextlib.contextmanager
def env(**values):
    saved = {key: os.environ.get(key) for key in values}
    os.environ.update({key: str(value) for key, value in values.items()})
    try:
        yield
    finally:
        for key, old in saved.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old


@contextlib.contextmanager
def patched(**attributes):
    with patched_on(m, **attributes):
        yield


@contextlib.contextmanager
def patched_on(module, **attributes):
    saved = {key: getattr(module, key) for key in attributes}
    for key, value in attributes.items():
        setattr(module, key, value)
    try:
        yield
    finally:
        for key, value in saved.items():
            setattr(module, key, value)


def _collector():
    delivered: list[tuple[str, str]] = []

    def deliver(title: str, message: str) -> None:
        delivered.append((title, message))

    return delivered, deliver


def test_state_health_fields_default_and_old_state_loads() -> None:
    fresh = m.State()
    assert fresh.last_success is None
    assert fresh.consecutive_failures == 0
    assert fresh.consecutive_deferrals == 0
    with app_dir():
        m.STATE_FILE.write_text(
            '{"installed_version": "1.8.1", "user_id": 12345, "last_error": null}',
            encoding="utf-8",
        )
        loaded = m.State.load()
        assert loaded.installed_version == "1.8.1"
        assert loaded.user_id == 12345
        assert loaded.last_success is None
        assert loaded.consecutive_failures == 0
        assert loaded.last_notified_fingerprint is None


def test_record_outcome_all_exit_codes() -> None:
    state = m.State()
    m.record_outcome(state, m.EXIT_OK)
    assert state.last_success is not None
    assert state.consecutive_failures == 0

    state.consecutive_failures = 2
    m.record_outcome(state, m.EXIT_ERROR)
    assert state.consecutive_failures == 3

    m.record_outcome(state, m.EXIT_NEEDS_2FA)
    assert state.consecutive_failures == 4

    m.record_outcome(state, m.EXIT_DEFERRED)
    assert state.consecutive_deferrals == 1
    assert state.consecutive_failures == 4

    m.record_outcome(state, m.EXIT_UPDATED)
    assert state.consecutive_failures == 0
    assert state.consecutive_deferrals == 0
    assert state.last_success is not None


def test_assess_health_cases() -> None:
    now = datetime.now(UTC).astimezone()
    fresh = m.State(last_success=now.isoformat(), last_run=now.isoformat())
    assert m.assess_health(fresh, now).ok

    failing = m.State(last_success=now.isoformat(), consecutive_failures=1, last_error="boom")
    verdict = m.assess_health(failing, now)
    assert not verdict.ok and "boom" in verdict.reason

    stale = m.State(last_success=(now - timedelta(days=9)).isoformat(), last_run=now.isoformat())
    assert not m.assess_health(stale, now).ok

    deferred = m.State(
        last_success=now.isoformat(),
        consecutive_deferrals=m.DEFAULT_DEFERRED_LIMIT,
    )
    assert not m.assess_health(deferred, now).ok

    single_deferral = m.State(last_success=now.isoformat(), consecutive_deferrals=1)
    assert m.assess_health(single_deferral, now).ok

    # a success clears a stale verdict
    recovering = m.State(last_success=(now - timedelta(days=9)).isoformat())
    assert not m.assess_health(recovering, now).ok
    m.record_outcome(recovering, m.EXIT_OK)
    assert m.assess_health(recovering, now).ok

    # the stale window is configurable
    with env(MORNINGDAW_STALE_DAYS=30):
        recent = m.State(last_success=(now - timedelta(days=9)).isoformat())
        assert m.assess_health(recent, now).ok


def test_maybe_notify_policy() -> None:
    delivered, deliver = _collector()
    state = m.State(
        installed_version="1.8.1",
        latest_version="1.8.2",
        consecutive_failures=1,
        last_error="login failed: WrongCredentials",
    )
    assert m.maybe_notify(state, m.EXIT_ERROR, deliver=deliver) is True
    assert len(delivered) == 1
    assert "1.8.1" in delivered[0][1] and "1.8.2" in delivered[0][1]

    # identical failure inside the reminder window stays quiet
    assert m.maybe_notify(state, m.EXIT_ERROR, deliver=deliver) is False
    assert len(delivered) == 1

    # a different failure is reported immediately
    state.last_error = "download refused: Not a valid token"
    assert m.maybe_notify(state, m.EXIT_ERROR, deliver=deliver) is True
    assert len(delivered) == 2

    # the same failure comes back once the reminder interval elapses
    now = datetime.now(UTC).astimezone()
    aged = m.State(
        consecutive_failures=1,
        last_error="login failed: WrongCredentials",
        last_notified_fingerprint=m._fingerprint("error", "login failed: WrongCredentials"),
        last_notified_at=(now - timedelta(days=4)).isoformat(),
    )
    assert m.maybe_notify(aged, m.EXIT_ERROR, deliver=deliver) is True

    # a healthy run never notifies
    healthy = m.State(last_success=now.isoformat())
    assert m.maybe_notify(healthy, m.EXIT_OK, deliver=deliver) is False

    # a long gap is mentioned even though the failure itself is the trigger
    before = m.State(last_success=(now - timedelta(days=9)).isoformat())
    prior = m.assess_health(before, now)
    assert not prior.ok and "no successful run" in prior.reason
    after_gap = m.State(
        last_success=(now - timedelta(days=9)).isoformat(),
        consecutive_failures=1,
        last_error="download refused: Not a valid token",
    )
    delivered.clear()
    assert m.maybe_notify(after_gap, m.EXIT_ERROR, deliver=deliver, prior=prior) is True
    assert "Before this run: no successful run" in delivered[0][1]


def test_notification_can_be_suppressed_without_state() -> None:
    delivered, deliver = _collector()
    state = m.State(consecutive_failures=1, last_error="boom")
    with env(MORNINGDAW_NO_NOTIFY="1"):
        assert m.maybe_notify(state, m.EXIT_ERROR, deliver=deliver) is False
        assert state.last_notified_fingerprint is None
        assert state.last_notified_at is None
    assert m.maybe_notify(state, m.EXIT_ERROR, deliver=deliver) is True
    assert len(delivered) == 1

    # the run-level opt-out is equally stateless
    quiet = m.State(consecutive_failures=1, last_error="boom")
    assert m.maybe_notify(quiet, m.EXIT_ERROR, allow=False, deliver=deliver) is False
    assert quiet.last_notified_fingerprint is None


def test_notification_failure_never_raises() -> None:
    def boom(title: str, message: str) -> None:
        raise RuntimeError("no channel available")

    state = m.State(consecutive_failures=1, last_error="boom")
    assert m.maybe_notify(state, m.EXIT_ERROR, deliver=boom) is False
    assert state.last_notified_fingerprint is None


def _run_args(*extra: str):
    return m.build_parser().parse_args(["run", *extra])


def test_cmd_run_reports_codes_and_records_outcomes() -> None:
    delivered, deliver = _collector()
    update_feed = {
        "status": "OK",
        "data": [
            {
                "code": "MORNINGDAW",
                "items": [
                    {"software_platform": "windows", "latest_version": {"version_label": "1.9.0"}},
                    {"software_platform": "linux", "latest_version": {"version_label": "1.9.0"}},
                ],
            }
        ],
    }
    session = m.Session(token="stub", user_id=12345)
    library_190 = [
        {**LIBRARY[0], "latest_version": {**LIBRARY[0]["latest_version"], "version_label": "1.9.0"}},
        {**LIBRARY[1], "latest_version": {**LIBRARY[1]["latest_version"], "version_label": "1.9.0"}},
    ]

    def fake_sign_in(state, interactive=True, twofa=None):
        state.user_id = session.user_id
        return session

    with app_dir() as tmp:

        def fake_download(session_, user_id, version_id, dest, progress=None):
            Path(dest).write_bytes(b"PK\x03\x04" + b"0" * 2048)
            return Path(dest)

        common = dict(
            read_installed=lambda: {"version": "1.8.1", "build": None, "location": "", "uninstall": None},
            fetch_feed=lambda force=False: update_feed,
            sign_in=fake_sign_in,
            fetch_library=lambda session_, user_id: library_190,
            save_zip_name=lambda label, build, filename: tmp / "x.zip",
            download_installer=fake_download,
            verify_zip=lambda path: {"sha256": "0" * 64, "checksum_ok": True, "notes": []},
            install_zip=lambda path, state, force=False: m.EXIT_UPDATED,
            prune_installers=lambda: None,
            notify=deliver,
        )

        # up to date -> EXIT_OK and a fresh success timestamp
        with patched(**{**common, "read_installed": lambda: {"version": "1.9.0", "build": None, "location": "", "uninstall": None}}):
            m.STATE_FILE.write_text("{}", encoding="utf-8")
            assert m.cmd_run(_run_args()) == m.EXIT_OK
            assert m.State.load().last_success is not None

        # install path -> EXIT_UPDATED, and a raising notifier cannot change it
        with patched(**{**common, "notify": lambda title, message: (_ for _ in ()).throw(RuntimeError("boom"))}):
            assert m.cmd_run(_run_args()) == m.EXIT_UPDATED

        # error path -> EXIT_ERROR, failure counted, notification attempted
        def failing_sign_in(state, interactive=True, twofa=None):
            raise m.AuthError("login failed: WrongCredentials")

        with patched(**{**common, "sign_in": failing_sign_in}):
            before = len(delivered)
            assert m.cmd_run(_run_args()) == m.EXIT_ERROR
            saved = m.State.load()
            assert saved.consecutive_failures >= 1
            assert len(delivered) > before

        # 2FA path -> EXIT_NEEDS_2FA

        def needs_2fa(state, interactive=True, twofa=None):
            raise m.Needs2FA("challenge")

        with patched(**{**common, "sign_in": needs_2fa}):
            assert m.cmd_run(_run_args()) == m.EXIT_NEEDS_2FA

        # dry run: same code, and no health bookkeeping
        with app_dir():
            with patched(**common):
                assert m.cmd_run(_run_args("--dry-run")) == m.EXIT_UPDATED
                assert m.cmd_run(_run_args("--dry-run", "--no-notify")) == m.EXIT_UPDATED
                assert m.State.load().consecutive_failures == 0


# --- install-execution (fix-install-outcome-reporting) --------------------

import types  # noqa: E402
import zipfile  # noqa: E402


def _fake_installer_zip(tmp: Path) -> Path:
    path = tmp / "MorningDAW-1.9.0-build-1-Windows-x64.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("MorningDAW-1.9.0-build-1-Windows-x64.exe", b"MZ" + b"0" * 2048)
    return path


def test_installer_status_mapping() -> None:
    with patched(_installer_status=lambda *args: 0):
        assert m._run_installer(Path("setup.exe"), "/VERYSILENT") == 0

    with patched(_installer_status=lambda *args: 1):
        try:
            m._run_installer(Path("setup.exe"), "/VERYSILENT")
        except m.UpdaterError as exc:
            assert "cancelled" in str(exc)
        else:
            raise AssertionError("a cancelled setup was accepted as success")

    with patched(_installer_status=lambda *args: 99):
        try:
            m._run_installer(Path("setup.exe"), "/VERYSILENT")
        except m.UpdaterError as exc:
            assert "status 99" in str(exc)
        else:
            raise AssertionError("an unknown failure status was accepted")


def test_installer_outcome_parsing() -> None:
    assert m._parse_installer_outcome('{"ok":true,"code":0}')["code"] == 0
    refused = m._parse_installer_outcome(
        '{"ok":false,"error":"The operation was canceled by the user"}'
    )
    assert refused["ok"] is False and "canceled" in refused["error"]
    for bad in ("", "not json", "[1,2]"):
        try:
            m._parse_installer_outcome(bad)
        except m.UpdaterError:
            continue
        raise AssertionError(f"{bad!r} was accepted as an installer outcome")


def test_privileged_run_returns_the_process_status() -> None:
    class Completed:
        returncode = 3

    seen: list[list[str]] = []

    def fake_run(args, **kwargs):
        seen.append(list(args))
        return Completed()

    fake_subprocess = types.SimpleNamespace(run=fake_run, CREATE_NO_WINDOW=0)
    with patched(is_admin=lambda: True, subprocess=fake_subprocess):
        status = m._installer_status(Path("C:/tmp/setup.exe"), "/VERYSILENT", 30)
    assert status == 3
    assert seen and seen[0][0].endswith("setup.exe")


def test_install_zip_records_state_only_after_success() -> None:
    with app_dir() as tmp:
        zip_path = _fake_installer_zip(tmp)
        good = m.State(
            installed_version="1.8.0", pending_version="1.9.0", latest_version="1.9.0"
        )
        with patched(
            is_running=lambda: False,
            PLATFORM=types.SimpleNamespace(apply_payload=lambda work, timeout: None),
            read_installed=lambda: {
                "version": "1.9.0",
                "build": "1",
                "location": "C:/Program Files/MorningDAW/",
                "uninstall": None,
            },
        ):
            assert m.install_zip(zip_path, good) == m.EXIT_UPDATED
        assert good.installed_version == "1.9.0"
        assert good.pending_version is None

        def refuse(work, timeout):
            raise m.UpdaterError(m._installer_failure(1))

        bad = m.State(
            installed_version="1.8.0", pending_version="1.9.0", latest_version="1.9.0"
        )
        with patched(
            is_running=lambda: False,
            PLATFORM=types.SimpleNamespace(apply_payload=refuse),
        ):
            try:
                m.install_zip(zip_path, bad)
            except m.UpdaterError as exc:
                assert "cancelled" in str(exc)
            else:
                raise AssertionError("a cancelled setup was recorded as installed")
        assert bad.installed_version == "1.8.0"
        assert bad.pending_version == "1.9.0"


def test_install_command_reports_failure_as_exit_error() -> None:
    def refuse(work, timeout):
        raise m.UpdaterError(m._installer_failure(2))

    with app_dir() as tmp:
        zip_path = _fake_installer_zip(tmp)
        with patched(
            is_running=lambda: False,
            PLATFORM=types.SimpleNamespace(apply_payload=refuse),
        ):
            assert m.main(["install", "--zip", str(zip_path)]) == m.EXIT_ERROR


# --- gui-frontend (add-gui-frontend) -------------------------------------


def _gui_module():
    """The GUI module, or None where tkinter is unavailable (headless CI)."""
    try:
        import morningdaw_gui as gui
    except Exception:  # noqa: BLE001 - tkinter is optional outside a desktop
        return None
    return gui


def test_gui_picks_a_family_the_display_has() -> None:
    gui = _gui_module()
    if gui is None:
        return

    assert gui.pick_family(("Segoe UI", "DejaVu Sans"), {"DejaVu Sans"}) == "DejaVu Sans"
    assert gui.pick_family(("Segoe UI",), {"Cantarell"}) is None
    assert gui.pick_family(gui.UI_FAMILIES, {"Helvetica"}) == "Helvetica"
    assert gui.pick_family(gui.MONO_FAMILIES, {"DejaVu Sans Mono"}) == "DejaVu Sans Mono"
    # X11 reports lower case; the family is returned as the toolkit spells it
    assert gui.pick_family(("Segoe UI", "DejaVu Sans"), {"dejavu sans"}) == "dejavu sans"
    assert gui.pick_family(gui.MONO_FAMILIES, {"nimbus mono l"}) == "nimbus mono l"


def test_gui_wraps_values_to_their_card() -> None:
    gui = _gui_module()
    if gui is None:
        return

    assert gui.wrap_width(300) == 300 - 2 * gui.CARD_PADX
    assert gui.wrap_width(10) == gui.MIN_WRAP

def test_gui_falls_back_to_ascii_punctuation_without_xft() -> None:
    gui = _gui_module()
    if gui is None:
        return

    class CoreFontTk:
        class tk:  # noqa: N801 - stands in for a Tk root
            @staticmethod
            def call(*_args):
                return "x11"

    saved = dict(gui._TEXT)
    try:
        gui._fit_punctuation(CoreFontTk())
        assert gui._TEXT["dash"] == "-"
        assert gui._TEXT["ellipsis"] == "..."
        assert gui._TEXT["arrow"] == "->"
        assert gui._plain_text("* one").startswith("- ")
    finally:
        gui._TEXT.clear()
        gui._TEXT.update(saved)


def _gui_state(gui_module) -> None:
    state = m.State(installed_version="1.8.4", latest_version="1.8.4")
    state.email = "someone@example.com"
    state.last_success = datetime.now(UTC).isoformat()
    state.save()


def test_gui_long_values_fit_their_cards() -> None:
    gui = _gui_module()
    if gui is None:
        return

    with app_dir():
        _gui_state(gui)
        with patched(
            read_installed=lambda: {"version": "1.8.4", "build": None, "location": "", "uninstall": None},
            is_running=lambda: False,
        ):
            window = _gui_window(gui)
            try:
                window.deiconify()
                window.update()
                for name in ("Account", "Health"):
                    label = window._labels[name]
                    card = label.master
                    assert label.winfo_reqwidth() <= card.winfo_width(), name
                    assert label.winfo_reqheight() <= card.winfo_height(), name
            finally:
                window.destroy()


def test_gui_rewraps_when_the_window_resizes() -> None:
    gui = _gui_module()
    if gui is None:
        return

    with app_dir():
        _gui_state(gui)
        with patched(
            read_installed=lambda: {"version": "1.8.4", "build": None, "location": "", "uninstall": None},
            is_running=lambda: False,
        ):
            window = _gui_window(gui)
            try:
                window.deiconify()
                window.geometry("820x800")
                window.update()
                # the minimum width is whatever the action row needs, not a guess
                assert window.minsize()[0] >= window._controls.winfo_reqwidth()
                narrowest = window.minsize()[0]
                window.geometry(f"{narrowest}x560")
                window.update()
                narrow = int(window._labels["Account"].cget("wraplength"))
                assert narrow >= gui.MIN_WRAP
                window.geometry(f"{narrowest + 200}x560")
                window.update()
                wide = int(window._labels["Account"].cget("wraplength"))
                assert wide > narrow
                window.geometry(f"{narrowest}x560")
                window.update()
                assert int(window._labels["Account"].cget("wraplength")) == narrow
            finally:
                window.destroy()


def test_gui_status_lines_report_the_same_facts() -> None:
    gui = _gui_module()
    if gui is None:
        return

    now = datetime.now(UTC).astimezone()
    state = m.State(
        installed_version="1.8.1",
        latest_version="1.9.0",
        pending_version=None,
        email="someone@example.com",
        last_success=now.isoformat(),
    )
    health = m.assess_health(state, now)
    lines = dict(gui.status_lines(state, {"version": "1.8.1"}, False, health))

    assert lines["Installed"] == "1.8.1"
    assert lines["Newest known"] == "1.9.0"
    assert lines["Pending install"] == "none"
    assert lines["MorningDAW"] == "not running"
    assert lines["Account"] == "someone@example.com"
    assert "healthy" in lines["Health"]
    assert lines["Failed runs"] == "0"
    assert set(lines) == set(gui.FIELDS)


def test_gui_acts_only_through_the_engine() -> None:
    source = (Path(__file__).resolve().parent.parent / "morningdaw_gui.py").read_text(
        encoding="utf-8"
    )
    # the window must not write state or credentials itself
    for forbidden in ("State.save", "store_credentials", "keyring", "delete_password"):
        assert forbidden not in source, f"the window writes state itself: {forbidden}"
    # ...and the actions it offers must go through the engine
    for required in (
        "engine.run_update",
        "engine.login_and_store",
        "engine.install_zip",
        "engine.verify_zip",
    ):
        assert required in source, f"the window bypasses the engine: {required}"


class _FakeRelease:
    def __init__(self, version: str) -> None:
        self.version = version
        self.display = version
        self.notes = "- a note from the release"


def _pump_gui(window, seconds: float = 5.0, until=None) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        window.update()
        time.sleep(0.02)
        if until is not None and until():
            return True
    return until() if until is not None else True


def _gui_window(module):
    window = module.UpdaterWindow()
    window.withdraw()
    return window


def _log_text(window) -> str:
    return window._log.get("1.0", "end")


def test_gui_refresh_picks_up_a_state_change() -> None:
    gui = _gui_module()
    if gui is None:
        return

    installed_stub = lambda: {  # noqa: E731
        "version": "1.8.1",
        "build": None,
        "location": "",
        "uninstall": None,
    }
    with app_dir():
        now = datetime.now(UTC).astimezone()
        state = m.State(installed_version="1.8.1", latest_version="1.8.1")
        state.last_success = now.isoformat()
        state.save()

        with patched_on(gui, REFRESH_MS=80), patched(
            read_installed=installed_stub, is_running=lambda: False
        ):
            window = _gui_window(gui)
            try:
                assert "healthy" in window._vars["Health"].get()
                state.last_success = (now - timedelta(days=9)).isoformat()
                state.save()
                assert _pump_gui(
                    window, 2.0, until=lambda: "unhealthy" in window._vars["Health"].get()
                )
                assert "unhealthy" in window._vars["Health"].get()
            finally:
                window.destroy()


def test_gui_check_reports_current_and_available() -> None:
    gui = _gui_module()
    if gui is None:
        return

    def window_for(installed: str):
        return patched(
            read_installed=lambda: {
                "version": installed,
                "build": None,
                "location": "",
                "uninstall": None,
            },
            fetch_feed=lambda force=False: {},
            latest_release=lambda feed: _FakeRelease("1.9.0"),
        )

    with app_dir():
        with patched_on(gui, REFRESH_MS=60000), patched(is_running=lambda: False):
            window = _gui_window(gui)
            try:
                with window_for("1.9.0"):
                    window.start_check()
                    assert _pump_gui(window, 5.0, until=lambda: not window._busy)
                assert "Up to date (1.9.0)" in _log_text(window)

                with window_for("1.8.1"):
                    window.start_check()
                    assert _pump_gui(window, 5.0, until=lambda: not window._busy)
                assert "Update available: 1.8.1" in _log_text(window)
            finally:
                window.destroy()


def test_gui_check_failure_is_reported_without_a_dialog() -> None:
    gui = _gui_module()
    if gui is None:
        return

    def broken(force=False):
        raise RuntimeError("simulated network failure")

    with app_dir():
        with patched_on(gui, REFRESH_MS=60000), patched(is_running=lambda: False):
            window = _gui_window(gui)
            try:
                with patched(fetch_feed=broken):
                    window.start_check()
                    assert _pump_gui(window, 5.0, until=lambda: not window._busy)
                assert "Check failed: simulated network failure" in _log_text(window)
                assert window.winfo_exists()
            finally:
                window.destroy()


def test_gui_single_instance_guard() -> None:
    gui = _gui_module()
    if gui is None:
        return

    if sys.platform != "win32":
        return
    # A real window may be open on this machine; use a private mutex name so the
    # test measures the guard, not the developer's desktop.
    with patched_on(gui, MUTEX_NAME=f"Local\\morningdaw-update-test-{os.getpid()}"):
        assert gui.acquire_mutex() is True
        assert gui.acquire_mutex() is False


# --- platform-support phase A --------------------------------------------


def test_library_entry_is_chosen_per_platform() -> None:
    assert m.library_entry_for_platform(LIBRARY, "windows")["software_id"] == 13
    assert m.library_entry_for_platform(LIBRARY, "linux")["software_id"] == 15
    try:
        m.library_entry_for_platform(LIBRARY, "macos")
    except m.UpdaterError as exc:
        assert "macos" in str(exc)
    else:
        raise AssertionError("a missing platform build was not refused")
    try:
        m.library_entry_for_platform(LIBRARY, "plan9")
    except m.UpdaterError as exc:
        assert "plan9" in str(exc)
    else:
        raise AssertionError("an unknown platform was not refused")


def test_state_dir_follows_the_platform() -> None:
    windows = m.default_state_dir("windows")
    linux = m.default_state_dir("linux")
    macos = m.default_state_dir("macos")
    assert windows.name == "morningdaw-update"
    assert "morningdaw-update" in str(linux) and ".local" in str(linux)
    assert "Application Support" in str(macos)


def test_linux_reads_installed_version_from_the_binary() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        app = Path(tmp) / "app"
        app.mkdir()
        (app / "morningdaw").write_bytes(b"#!/bin/sh\n")
        (app / "uninstall.sh").write_text("#!/bin/sh\n", encoding="utf-8")
        linux = m.LinuxPlatform()
        with env(MORNINGDAW_APP_DIR=tmp), patched(_binary_version=lambda binary: "1.8.1"):
            installed = linux.read_installed()
        assert installed["version"] == "1.8.1"
        assert installed["location"] == tmp
        assert installed["uninstall"].endswith("uninstall.sh")

        empty = m.LinuxPlatform()
        with env(MORNINGDAW_APP_DIR=str(Path(tmp) / "nowhere")):
            assert empty.read_installed()["version"] is None


def test_linux_applies_a_tarball_payload() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        payload = root / "MorningDAW-1.9.0-build-1-Linux-x86_64"
        (payload / "app").mkdir(parents=True)
        (payload / "app" / "morningdaw").write_bytes(b"binary-1.9.0")
        work = root / "work"
        work.mkdir()
        archive = work / "payload.tar.xz"
        with tarfile.open(archive, "w:xz") as tar:
            tar.add(payload, arcname=payload.name)

        target = root / "install"
        linux = m.LinuxPlatform()
        linux._link = lambda binary: None  # no ~/.local/bin in a test
        with env(MORNINGDAW_APP_DIR=str(target)):
            linux.apply_payload(work, 60)
            installed = target / "app" / "morningdaw"
            assert installed.read_bytes() == b"binary-1.9.0"

            # a second payload replaces the tree rather than nesting it
            payload2 = root / "MorningDAW-2.0.0-build-2-Linux-x86_64"
            (payload2 / "app").mkdir(parents=True)
            (payload2 / "app" / "morningdaw").write_bytes(b"binary-2.0.0")
            work2 = root / "work2"
            work2.mkdir()
            archive2 = work2 / "payload2.tar.xz"
            with tarfile.open(archive2, "w:xz") as tar:
                tar.add(payload2, arcname=payload2.name)
            linux.apply_payload(work2, 60)
            assert (target / "app" / "morningdaw").read_bytes() == b"binary-2.0.0"


def test_unsupported_platform_refuses_instead_of_guessing() -> None:
    base = m.Platform()
    for call in (base.read_installed, lambda: base.apply_payload(Path("."), 1)):
        try:
            call()
        except m.UpdaterError as exc:
            assert "not supported" in str(exc)
        else:
            raise AssertionError("an unsupported platform did not refuse")


def test_version_parsing_survives_the_real_banner() -> None:
    text = "MorningDAW - v1.8.1 [build 3634299]"
    assert m._version_from_text(text) == "1.8.1"
    assert m._version_from_text("morningdaw 2.0.0\n") == "2.0.0"
    assert m._version_from_text("build 3634299 only") is None
    assert m._version_from_text("") is None


def test_task_script_has_daily_and_logon_triggers() -> None:
    script = m._windows_task_script("03:00")
    assert '(New-ScheduledTaskTrigger -Daily -At "03:00")' in script
    assert '(New-ScheduledTaskTrigger -AtLogOn' in script
    assert "-LogonType Interactive" in script
    assert "Register-ScheduledTask" in script
    assert "-RunLevel Highest" in script


def test_task_script_can_skip_the_logon_trigger() -> None:
    script = m._windows_task_script("04:30", logon_trigger=False)
    assert '$triggers = @((New-ScheduledTaskTrigger -Daily -At "04:30"))' in script
    assert "-AtLogOn" not in script


def test_task_script_can_switch_to_s4u() -> None:
    script = m._windows_task_script("03:00", logon_type="S4U")
    assert "-LogonType S4U" in script
    assert "-LogonType Interactive" not in script


def test_license_file_is_shipped() -> None:
    root = Path(__file__).resolve().parent.parent
    license_path = root / "LICENSE"
    assert license_path.exists(), "a public repo needs a LICENSE"
    text = license_path.read_text(encoding="utf-8")
    assert "MIT License" in text
    assert "Copyright" in text


def test_pyproject_declares_a_license_expression() -> None:
    root = Path(__file__).resolve().parent.parent
    text = (root / "pyproject.toml").read_text(encoding="utf-8")
    assert 'license = "MIT"' in text
    assert "license-files" in text
    # PEP 639 replaced the classifier with the expression; both is an error.
    assert "License :: OSI Approved" not in text


def test_no_personal_email_in_the_repo() -> None:
    root = Path(__file__).resolve().parent.parent
    pattern = re.compile(r"[\w.+-]+@(gmail|outlook|hotmail|yahoo|icloud)\.com", re.I)
    skip_dirs = {".git", ".venv", "build", "dist", "node_modules"}
    offenders: list[str] = []
    for path in root.rglob("*"):
        if not path.is_file() or skip_dirs & set(path.parts):
            continue
        if path.suffix not in {".py", ".md", ".toml", ".yml", ".yaml", ".txt", ".json"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if pattern.search(text):
            offenders.append(str(path.relative_to(root)))
    assert not offenders, f"personal addresses found in: {offenders}"


def test_latest_release_follows_the_platform() -> None:
    feed = {
        "data": [
            {
                "code": "MORNINGDAW",
                "items": [
                    {"software_platform": "windows", "latest_version": {"version_label": "1.9.8"}},
                    {"software_platform": "linux", "latest_version": {"version_label": "1.9.9"}},
                    {"software_platform": "universal", "latest_version": {"version_label": "9.9.9"}},
                ],
            }
        ]
    }
    assert m.latest_release(feed, "windows").version == "1.9.8"
    linux = m.latest_release(feed, "linux")
    assert linux.version == "1.9.9"
    assert linux.platform == "linux"
    try:
        m.latest_release(feed, "macos")
    except m.UpdaterError as exc:
        assert "macos" in str(exc)
    else:
        raise AssertionError("a missing platform build was not refused")


def test_platform_matching_uses_whole_words() -> None:
    mac = {"platform": "darwin", "name": "MorningDAW (Mac)"}
    assert not m._matches_platform(mac, m.PLATFORM_ALIASES["windows"])
    assert m._matches_platform(mac, m.PLATFORM_ALIASES["macos"])
    assert not m._matches_platform({"platform": "universal"}, m.PLATFORM_ALIASES["windows"])


def test_linux_payload_failure_restores_the_previous_install() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        target = root / "install"
        (target / "app").mkdir(parents=True)
        (target / "app" / "morningdaw").write_bytes(b"old-binary")

        payload = root / "payload" / "MorningDAW-2.0.0-build-2-Linux-x86_64"
        (payload / "app").mkdir(parents=True)
        (payload / "app" / "morningdaw").write_bytes(b"new-binary")
        work = root / "work"
        work.mkdir()
        with tarfile.open(work / "payload.tar.xz", "w:xz") as tar:
            tar.add(payload, arcname=payload.name)

        linux = m.LinuxPlatform()
        linux._link = lambda binary: None
        real_rename = Path.rename

        def flaky(self, dst):
            if self.name == payload.name and Path(dst) == target:
                raise OSError("simulated swap failure")
            return real_rename(self, dst)

        with env(MORNINGDAW_APP_DIR=str(target)), patched_on(Path, rename=flaky):
            try:
                linux.apply_payload(work, 60)
            except OSError:
                pass
            else:
                raise AssertionError("a failed swap was swallowed")
            assert (target / "app" / "morningdaw").read_bytes() == b"old-binary"
            assert not (root / ".install.old").exists()


def test_run_update_records_unexpected_errors() -> None:
    def boom():
        raise OSError("disk unreadable")

    with app_dir():
        with patched(read_installed=boom):
            state = m.State()
            assert m.run_update(state, interactive=False, no_notify=True) == m.EXIT_ERROR
            assert "disk unreadable" in (state.last_error or "")
            assert state.last_success is None
            assert state.consecutive_failures == 1


def test_failed_notification_is_not_recorded_as_delivered() -> None:
    state = m.State(consecutive_failures=1, last_error="boom")
    assert m.maybe_notify(state, m.EXIT_ERROR, deliver=lambda title, message: False) is False
    assert state.last_notified_at is None
    assert state.last_notified_fingerprint is None


def test_setup_logging_does_not_stack_handlers() -> None:
    with app_dir():
        try:
            m.setup_logging(quiet=True)
            assert len(m.log.handlers) == 1
            m.setup_logging(quiet=True)
            assert len(m.log.handlers) == 1
        finally:
            for handler in list(m.log.handlers):
                m.log.removeHandler(handler)
                handler.close()


def test_run_skips_when_the_library_is_not_newer() -> None:
    feed = {
        "data": [
            {
                "code": "MORNINGDAW",
                "items": [
                    {"software_platform": "windows", "latest_version": {"version_label": "1.9.9"}},
                    {"software_platform": "linux", "latest_version": {"version_label": "1.9.9"}},
                ],
            }
        ]
    }
    session = m.Session(token="stub", user_id=12345)
    installed = {"version": "1.8.1", "build": None, "location": "", "uninstall": None}
    library = [
        {
            "software_id": 13,
            "name": "MorningDAW (WIN)",
            "platform": "windows",
            "latest_version": {"id": 1, "version_label": "1.8.1", "filename": "x.zip"},
        },
        {
            "software_id": 15,
            "name": "MorningDAW (Linux)",
            "platform": "linux",
            "latest_version": {"id": 2, "version_label": "1.8.1", "filename": "x-linux.zip"},
        },
    ]

    def fake_sign_in(state, interactive=True, twofa=None):
        state.user_id = 12345
        return session

    def should_not_download(*args, **kwargs):
        raise AssertionError("downloaded a build that is not newer than the installed one")

    with app_dir():
        with patched(
            read_installed=lambda: installed,
            fetch_feed=lambda force=False: feed,
            sign_in=fake_sign_in,
            fetch_library=lambda session_, user_id: library,
            download_installer=should_not_download,
        ):
            assert m.cmd_run(_run_args()) == m.EXIT_OK


def test_unsupported_platform_names_itself() -> None:
    unsupported = m.UnsupportedPlatform("macos")
    try:
        unsupported.read_installed()
    except m.UpdaterError as exc:
        assert "macos" in str(exc)
    else:
        raise AssertionError("an unsupported platform did not refuse")


def test_verify_zip_ignores_hashes_in_a_non_checksum_text_file() -> None:
    import hashlib as _hashlib

    payload = b"installer bytes"
    with tempfile.TemporaryDirectory() as tmp:
        harmless = Path(tmp) / "readme.zip"
        with zipfile.ZipFile(harmless, "w") as archive:
            archive.writestr("MorningDAW-1.9.0-build-1-Windows-x64.exe", payload)
            archive.writestr("README.txt", "an old hash was " + "a" * 64 + "\n")
        assert m.verify_zip(harmless)["checksum_ok"] is None

        digest = _hashlib.sha256(payload).hexdigest()
        named = Path(tmp) / "named.zip"
        with zipfile.ZipFile(named, "w") as archive:
            archive.writestr("MorningDAW-1.9.0-build-1-Windows-x64.exe", payload)
            archive.writestr(
                "checksums.txt", f"{digest}  MorningDAW-1.9.0-build-1-Windows-x64.exe\n"
            )
        assert m.verify_zip(named)["checksum_ok"] is True

        tampered = Path(tmp) / "tampered.zip"
        with zipfile.ZipFile(tampered, "w") as archive:
            archive.writestr("MorningDAW-1.9.0-build-1-Windows-x64.exe", b"tampered")
            archive.writestr(
                "checksums.txt", f"{digest}  MorningDAW-1.9.0-build-1-Windows-x64.exe\n"
            )
        assert m.verify_zip(tampered)["checksum_ok"] is False


def test_manual_install_and_rollback_record_outcomes() -> None:
    with app_dir() as tmp:
        installers = tmp / "installers"
        installers.mkdir()
        kept = installers / "MorningDAW-1.8.1-build-9-Windows-x64.zip"
        kept.write_bytes(b"PK")
        given = tmp / "given.zip"
        given.write_bytes(b"PK")

        with patched(
            INSTALLER_DIR=installers,
            install_zip=lambda path, state, force=False: m.EXIT_UPDATED,
            verify_zip=lambda path: {"sha256": "0" * 64, "checksum_ok": True, "notes": []},
        ):
            m.State(consecutive_deferrals=2, consecutive_failures=1, latest_version="1.8.1").save()
            code = m.cmd_install(m.build_parser().parse_args(["install", "--zip", str(given)]))
            assert code == m.EXIT_UPDATED
            saved = m.State.load()
            assert saved.consecutive_deferrals == 0
            assert saved.consecutive_failures == 0
            assert saved.last_success is not None

            m.State(consecutive_deferrals=2, consecutive_failures=1, latest_version="1.8.1").save()
            code = m.cmd_rollback(
                m.build_parser().parse_args(["rollback", "--version", "1.8.1"])
            )
            assert code == m.EXIT_UPDATED
            saved = m.State.load()
            assert saved.consecutive_deferrals == 0
            assert saved.consecutive_failures == 0


def test_gui_direct_launch_configures_logging() -> None:
    gui = _gui_module()
    if gui is None:
        return
    with app_dir():
        m.log.handlers.clear()
        try:
            with patched_on(gui, run_selftest=lambda: 0):
                assert gui.main(["--selftest"]) == 0
            assert len(m.log.handlers) == 1
            assert isinstance(m.log.handlers[0], logging.FileHandler)
        finally:
            for handler in list(m.log.handlers):
                m.log.removeHandler(handler)
                handler.close()


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for test in tests:
        test()
        print(f"ok  {test.__name__}")
    print(f"\n{len(tests)} tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
