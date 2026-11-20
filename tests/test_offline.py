"""Offline checks for morningdaw-update. No network, no credentials.

Run with:  python tests/test_offline.py
"""

from __future__ import annotations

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
                }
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


def test_2fa_shape() -> None:
    assert LOGIN_2FA["status"] == "NEEDS_2FA"
    assert LOGIN_2FA["data"]["challenge"] == "abc123"


def test_library_parsing() -> None:
    entry = m.windows_library_entry(LIBRARY)
    assert entry["software_id"] == 13
    assert m.newest_version_id(entry) == 294


def test_zip_name() -> None:
    path = m.save_zip_name(
        "1.7.7", "3621054", "MorningDAW-1.7.7-build-3621054-Windows-x64.zip"
    )
    assert path.name == "MorningDAW-1.7.7-build-3621054-Windows-x64.zip"
    fallback = m.save_zip_name("1.7.7", "3621054", None)
    assert fallback.name == "MorningDAW-1.7.7-build3621054-Windows.zip"


def main() -> int:
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for test in tests:
        test()
        print(f"ok  {test.__name__}")
    print(f"\n{len(tests)} tests passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
