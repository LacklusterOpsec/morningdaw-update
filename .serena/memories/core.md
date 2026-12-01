# morningdaw-update — core

Unattended updater for MorningDAW (Morningdew Media). Windows and Linux; macOS deliberately refused.

## Layout
- `morningdaw_update.py` — engine + CLI, one module. Sections in order: errors, state, health/notify, versions, http, auth, library/download, install, housekeeping, platforms, CLI.
- `morningdaw_gui.py` — Tkinter window (`gui` subcommand). It can update, sign in, roll back and install a file, but only through engine calls (`run_update`, `login_and_store`, `install_zip`); it never writes state or credentials itself, and a test enforces that.
- `morningdaw_tui.py` — Textual TUI (`tui`), thin wrapper over the engine.
- `tests/test_offline.py` — the entire suite: plain asserts, no pytest, run by `main()`.
- `openspec/specs/**` — behavioural source of truth (run-health, install-execution, gui-frontend, platform-support).
- `docs/api.md` — reverse-engineered PHP backend; `docs/platforms.md` — PLATFORM interface and per-platform status.
- `.github/workflows/tests.yml` — windows-latest + ubuntu-latest suites, plus a Linux platform job.

## Invariants
- The engine never calls an OS API directly: platform differences live in `Platform` subclasses behind `PLATFORM`. A new `sys.platform` check outside that seam is a regression.
- All front-ends share `State`, `read_installed`, `assess_health` and the exit codes. The GUI never writes state.
- Exit codes: 0 ok, 10 updated, 20 deferred, 30 error, 40 needs 2FA.
- `State.save()` writes atomically into the per-platform state dir.
- Specs describe behaviour; these memories describe operation. Never restate a spec here.

Read `mem:tech_stack` for the runtime shape, `mem:suggested_commands` for how to run and verify, `mem:conventions` for code patterns, `mem:gotchas` for traps that already cost time, `mem:task_completion` for the done checklist.