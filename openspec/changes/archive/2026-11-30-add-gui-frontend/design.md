# Design

## Context

See `proposal.md` — Why. Facts that shape this:

- `morningdaw_tui.py` proves the pattern: a front-end module that imports the
  engine and calls public functions. The engine imports only the standard library
  at module level (httpx, keyring, rich are imported inside functions), so a GUI
  process does not pay for Textual.
- The facts to display all come from `State.load()`, `read_installed()`,
  `is_running()` and `assess_health()`. None of them write anything.
- `fetch_feed(force=...)` blocks on HTTP for up to 60 s and honours a 20 h cache;
  it must never run on the UI thread.
- The scheduled task and the TUI can already write `state.json`; a read-only
  window cannot make that race worse, which is the main reason this change stops
  at "look, don't touch".

## Goals / Non-Goals

**Goals:**

- A window that opens in well under a second when the feed cache is cold, because
  no network call happens before the window is drawn.
- One code path for "what the facts are" (`status_lines`), used by the window and
  testable without a display.
- No new dependency, no packaging, no admin rights.

**Non-Goals:**

- Replacing the TUI, or offering mutation of any kind.
- Tray icon, notifications from the window, or remembering window geometry.
- A native-feeling look. Tkinter is honest about being Tkinter.

## Decisions

**1. Tkinter, not WebView2 or Qt.**
Tkinter ships with CPython, so the tool keeps its "uv resolves four dependencies"
property and can be run from a checkout on any Windows box. WebView2 would mean
`pywebview` + `pythonnet`, and Qt means a ~200 MB wheel. The window is a status
panel with three buttons; the ceiling of what Tkinter can express is far above
that. If the shell earns more screens, replacing the view layer is a contained
job because the engine seam is already the only coupling.

**2. Facts are computed once per refresh, in a pure function.**
`status_lines(state, installed, running, health)` returns labelled strings. The
window only assigns them to `StringVar`s; tests assert on the strings. This is the
same trick `cmd_status` plays with its table, without dragging Rich into a GUI.

**3. Network work runs on a worker thread and hands results back through a queue.**
Tkinter is single-threaded, so widget methods must not be called from a worker.
Calling `after()` from a worker is equally unsafe: with the main loop not
pumping it raises `RuntimeError: main thread is not in main loop`, and even with
a loop it is not a documented thread-safe path. Workers therefore put callables
on a `queue.Queue`, and the UI thread drains it every 100 ms via
`after(100, _poll_results)` — the pump stays on the main thread, where Tk
expects it.

**4. Single instance via a named Windows mutex.**
`CreateMutexW(NULL, True, "Local\\morningdaw-update-gui")`, then
`GetLastError() == ERROR_ALREADY_EXISTS`. Released by process exit; no lock file,
no stale state, works per session (`Local\`) so two users can each have a window.

**5. Read-only is enforced by what the module imports.**
The GUI calls `State.load`, `read_installed`, `is_running`, `assess_health`,
`fetch_feed`, `latest_release`. It never calls `State.save`, `sign_in`,
`download_installer` or `install_zip`. A test asserts the GUI module's source
contains no call to those four — cheap, and it fails loudly when the next change
tries to sneak an Update button into the shell.

**6. `--selftest` builds the window, refreshes once, prints the facts, exits.**
Gives the test suite a way to exercise widget construction and refresh without a
human, and gives a future packager a smoke test.

**7. Subcommand `gui`, with the console caveat stated rather than hidden.**
`uv run --script morningdaw_update.py gui` keeps a console window attached. Making
that disappear is a packaging problem (`pythonw`, shortcut, PyInstaller) and is
out of scope; the README says so.

## Risks / Trade-offs

- **Tkinter looks dated and does not scale crisply on high-DPI displays** → set
  `tk scaling` from the system DPI and accept the rest; the window is a status
  panel, not a product surface.
- **A 5 s refresh timer reads the registry and `tasklist`** — `tasklist` costs
  ~10–20 ms. Acceptable; the check is skipped while a worker is busy.
- **Single-instance mutex fails if two windows are launched within the same
  millisecond in different sessions** → `Local\` namespaces are per session, so
  this is the intended behaviour, not a bug.
- **No test can assert what the window looks like** → the pure function and the
  import-surface test cover what can break silently; the layout is verified by
  opening it once.

## Migration Plan

None. Nothing existing changes; removing the module removes the feature.

## Open Questions

None blocking. Whether the follow-up (`add-gui-actions`) needs the prompt seam
before update/install is answered there, not here.