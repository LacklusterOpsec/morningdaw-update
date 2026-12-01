# Gotchas

- macOS payload is a `.pkg` with `os-version min=12.0` and needs root. A Big Sur machine cannot install it; `platform_key()` refuses darwin.
- Inno Setup preserves archived timestamps: `build-info.json` and `MorningDaw.exe` mtimes do NOT change on reinstall. Verify with `unins000.dat` mtime or registry `InstallDate`.
- Linux binary prints `MorningDAW - v1.8.1 [build 3634299]`. Without the `v` in the regex it captures `8.1`, which compares as newer than 1.8.1 — the updater then believes it is always current.
- Declined UAC returns 1223 (ERROR_CANCELLED); `ShellExecuteW`'s `rc > 32` success test passes it. Elevation now goes through `Start-Process -Verb RunAs -Wait -PassThru` with a JSON outcome.
- The schedule wrapper forwards `%*` only; the task passes `run --quiet`. Hardcoding the args in both places fails with argparse exit 2.
- WSL has no Secret Service and no notify-send; keyring needs a plaintext backend there and `login` cannot be exercised. `uv` is only on PATH in `bash -lc`, not `bash -c`.
- The public feed carries no build number; the filename in the user library does.
- `rollback` matched `--version` as a substring and fell back to the newest zip when nothing matched; it now compares version components, refuses ambiguity, and refuses an implicit newest that is older than `state.latest_version`. Explicit versions remain allowed (that is the point of a rollback).
- `verify_zip` used to match only `.exe`/`.zip` targets, so every Linux `.tar.xz` download failed verification and the install was refused. `_checksum_targets` now prefers the file whose name matches the checksum's stem, else any payload-shaped suffix.