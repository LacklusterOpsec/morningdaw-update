# Morningdew backend API

Reverse engineered from the shipped `MorningDaw.exe` (string table) and the
education site's web client (`assets/*.js`). Everything here is the same API the
official app and web client use for the account holder's own library.

Base: `https://edu.morningdewmedia.com`

All endpoints answer with `Content-Type: text/html` even when the body is JSON.
Check the body, not the header.

## 1. Public product feed

```
GET /api/backend/products.php?req=get_products
```

No authentication. Returns the full catalogue (~700 KB).

```json
{
  "status": "OK",
  "result": "",
  "data": [
    {
      "id": 33,
      "code": "MORNINGDAW",
      "name": "MorningDAW",
      "price": "0.0",
      "items": [
        {
          "software_id": 13,
          "software_platform": "windows",
          "software_requires_license": 1,
          "software_is_downloadable": 1,
          "access": 0,
          "latest_version": {
            "version_label": "1.7.7",
            "version_sort": 179,
            "description": "**Arrangement** ...",
            "filename": "MorningDAW-1.7.7-build-3621054-Windows-x64.zip"
          },
          "software_versions": [ ... ]
        }
      ]
    }
  ]
}
```

Use `code == "MORNINGDAW"`, then the item whose `software_platform` is
`windows`. `latest_version.version_label` is the version; the build number is in
the filename.

The shipped app uses this same call to populate its local `release_notes.json`
and `update_state.json`, which is why the app knows a new version exists without
being signed in.

## 2. Sign in

```
POST /api/backend/login.php
Content-Type: multipart/form-data
```

| field | value |
| --- | --- |
| `req` | `sign_in` |
| `data` | `{"email":"...","password":"..."}` |

Success:

```json
{
  "status": "OK",
  "data": { "Id": 12345, "UserType": 1, "FirstName": "..." },
  "userSession": { "data": { "GUID": "00000000-..." } }
}
```

The token is `userSession.data.GUID`. Send it as `Authorization: <GUID>` on
library calls. It is short-lived; treat it as disposable.

Two-factor:

```json
{ "status": "NEEDS_2FA", "data": { "challenge": "..." } }
```

Then:

```
POST /api/backend/login.php
req=sign_in_totp
data={"challenge":"...","code":"123456"}
```

Failure states seen in the client: `status_reason` of `TotpExpired`,
`SuspendedAccount`, `LockedAccount`.

## 3. User library

```
POST /api/backend/user_library.php
Authorization: <GUID>
Content-Type: multipart/form-data
```

| field | value |
| --- | --- |
| `req` | `get_user_downloads` |
| `data` | `{"user_id":12345}` |

Returns an array of software the account owns. The Windows entry:

```json
{
  "software_id": 13,
  "name": "MorningDAW (WIN)",
  "product_name": "MorningDAW",
  "access": "owner",
  "latest_version": {
    "id": 294,
    "version_label": "1.7.7",
    "filename": "MorningDAW-1.7.7-build-3621054-Windows-x64.zip",
    "portable_filename": "MorningDAW-1.7.7-build-3621054-Windows-x64-portable.zip",
    "download_count": 1234
  },
  "older_versions": [ ... 18 entries ... ]
}
```

`latest_version.id` is the `version_id` used for the download.

## 4. Download

The web client submits a hidden form to an iframe. The equivalent request:

```
POST /api/backend/user_library.php
Content-Type: multipart/form-data
```

| field | value |
| --- | --- |
| `req` | `download_software_version` |
| `data` | `{"version_id":294,"user_id":12345,"variant":"installer"}` |
| `token` | the GUID |

The response is the zip itself, not JSON. Errors still come back as JSON, so
check the body before writing it to disk:

```json
{ "status": "UNAUTHORIZED", "result": "Not a valid token" }
```

`variant` is `installer` for the setup build, or `portable` for the portable
zip (only when `portable_filename` is present).

## Other endpoints observed in the client

Not used by this tool, listed for completeness:

- `POST /api/backend/user_library.php` — `req=get_user_orders`,
  `req=get_user_app_licenses`, `req=get_user_download_history`,
  `req=revoke_user_software_access`, `req=regenerate_app_license`,
  `req=get_order_receipt`
- `POST /api/backend/products.php` — `req=get_top`
- `POST /api/backend/game_highscores.php`
- `POST /api/ajaxUpload.php`
- `POST /api/backend/security/abuse.php`
- `POST /api/backend/news.php`, `auth.php`, `course.php`, `course_progress.php`,
  `my_reviews.php`, `coach_manager.php`, `cart.php`, `stripe_checkout.php`

## Rate limiting

The site answers `429` to aggressive probing. The script caches the feed for 20
hours, retries at most three times, and honours `Retry-After`.

## CORS

The download endpoint exposes `Access-Control-Expose-Headers: Content-Disposition`,
so the filename is available to a browser client as well as to `curl`.
