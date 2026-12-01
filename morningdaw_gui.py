"""Read-only Tkinter front-end for morningdaw-update.

It shows what the engine knows and can ask the feed for news; it deliberately has
no way to install anything. Mutation belongs to a follow-up change, and keeping
this module read-only is what lets it run beside the scheduled task without
racing it over state.json.
"""

from __future__ import annotations

import ctypes
import logging
import queue
import sys
import threading
import tkinter as tk
from tkinter import scrolledtext, ttk

import morningdaw_update as engine

log = logging.getLogger("morningdaw-update.gui")

MUTEX_NAME = "Local\\morningdaw-update-gui"
REFRESH_MS = 5000
FIELDS = (
    "Installed",
    "Newest known",
    "Pending install",
    "MorningDAW",
    "Account",
    "Health",
    "Last success",
    "Failed runs",
)

_mutex_handle = None


def status_lines(state, installed: dict, running: bool, health) -> list[tuple[str, str]]:
    """The facts the window shows, as (label, value) pairs."""
    return [
        ("Installed", str(installed.get("version") or "unknown")),
        ("Newest known", state.latest_version or "unknown"),
        ("Pending install", state.pending_version or "none"),
        ("MorningDAW", "running" if running else "not running"),
        ("Account", state.email or "not signed in"),
        ("Health", f"{health.verdict} — {health.reason}"),
        ("Last success", state.last_success or "never"),
        ("Failed runs", str(state.consecutive_failures)),
    ]


def acquire_mutex() -> bool:
    """True when this process owns the session-local window mutex."""
    global _mutex_handle
    if sys.platform != "win32":
        return True
    kernel32 = ctypes.windll.kernel32
    _mutex_handle = kernel32.CreateMutexW(None, True, MUTEX_NAME)
    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(_mutex_handle)
        _mutex_handle = None
        return False
    return True


def _scale_for_dpi(root: tk.Tk) -> None:
    """Tk asks Windows for 96 dpi; nudge it towards the real scaling."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        dpi = root.winfo_fpixels("1i")
        root.tk.call("tk", "scaling", dpi / 72.0)
    except Exception:  # noqa: BLE001 - cosmetic only
        pass


class UpdaterWindow(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("MorningDAW updater")
        self.geometry("640x480")
        self.minsize(540, 400)
        self._busy = False
        self._vars: dict[str, tk.StringVar] = {}
        self._results: queue.Queue = queue.Queue()
        _scale_for_dpi(self)
        self._build()
        self.refresh()
        self.after(REFRESH_MS, self._tick)
        self.after(100, self._poll_results)

    # -- layout ---------------------------------------------------------

    def _build(self) -> None:
        frame = ttk.Frame(self, padding=12)
        frame.pack(fill="both", expand=True)

        grid = ttk.Frame(frame)
        grid.pack(fill="x")
        grid.columnconfigure(1, weight=1)
        for row, label in enumerate(FIELDS):
            ttk.Label(grid, text=label, width=16).grid(row=row, column=0, sticky="w", pady=1)
            var = tk.StringVar(value="…")
            ttk.Label(grid, textvariable=var, wraplength=440, justify="left").grid(
                row=row, column=1, sticky="w", pady=1
            )
            self._vars[label] = var

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(12, 8))
        self._check = ttk.Button(buttons, text="Check for updates", command=self.start_check)
        self._check.pack(side="left", padx=(0, 8))
        self._notes = ttk.Button(buttons, text="Changelog", command=self.start_notes)
        self._notes.pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="Refresh", command=self.refresh).pack(side="left", padx=(0, 8))
        ttk.Button(buttons, text="Close", command=self.destroy).pack(side="right")

        self._log = scrolledtext.ScrolledText(frame, height=12, wrap="word", state="disabled")
        self._log.pack(fill="both", expand=True)

    # -- state ----------------------------------------------------------

    def refresh(self) -> None:
        state = engine.State.load()
        installed = engine.read_installed()
        running = engine.is_running()
        health = engine.assess_health(state)
        for label, value in status_lines(state, installed, running, health):
            self._vars[label].set(value)

    def _tick(self) -> None:
        try:
            self.refresh()
        finally:
            self.after(REFRESH_MS, self._tick)

    def _post(self, callback) -> None:
        """Hand work back to the UI thread; never touch widgets off-thread."""
        self._results.put(callback)

    def _poll_results(self) -> None:
        try:
            while True:
                callback = self._results.get_nowait()
                try:
                    callback()
                except Exception:  # noqa: BLE001 - keep the pump alive
                    log.exception("a window callback failed")
        except queue.Empty:
            pass
        finally:
            self.after(100, self._poll_results)

    def write(self, message: str) -> None:
        self._log.configure(state="normal")
        self._log.insert("end", message.rstrip() + "\n")
        self._log.see("end")
        self._log.configure(state="disabled")

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        self._check.configure(state=state)
        self._notes.configure(state=state)

    # -- actions --------------------------------------------------------

    def start_check(self) -> None:
        if self._busy:
            return
        self._set_busy(True)
        self.write("Checking the feed…")
        threading.Thread(target=self._check_worker, daemon=True).start()

    def _check_worker(self) -> None:
        try:
            release = engine.latest_release(engine.fetch_feed(force=True))
            installed = engine.read_installed()
            if engine.version_newer(release.version, installed.get("version")):
                message = f"Update available: {installed.get('version')} → {release.display}"
            else:
                message = f"Up to date ({release.version})."
            self._post(lambda text=message: self._finish_check(text, None))
        except Exception as exc:  # noqa: BLE001 - reported to the user
            self._post(lambda error=exc: self._finish_check(None, error))

    def _finish_check(self, message: str | None, error: Exception | None) -> None:
        if error is not None:
            self.write(f"Check failed: {error}")
        else:
            self.write(message or "Check finished.")
        self._set_busy(False)
        self.refresh()

    def start_notes(self) -> None:
        if self._busy:
            return
        self._set_busy(True)
        self.write("Loading release notes…")
        threading.Thread(target=self._notes_worker, daemon=True).start()

    def _notes_worker(self) -> None:
        try:
            release = engine.latest_release(engine.fetch_feed())
            self._post(lambda rel=release: self._finish_notes(rel, None))
        except Exception as exc:  # noqa: BLE001
            self._post(lambda error=exc: self._finish_notes(None, error))

    def _finish_notes(self, release, error: Exception | None) -> None:
        if error is not None:
            self.write(f"Could not load release notes: {error}")
        else:
            self.write(f"— {release.display} —")
            for line in (release.notes or "(no notes published)").splitlines():
                self.write(line)
        self._set_busy(False)


def run_selftest() -> int:
    """Build the window, take one reading, print it, exit."""
    window = UpdaterWindow()
    try:
        window.update_idletasks()
        window.update()
        for label in FIELDS:
            print(f"{label}: {window._vars[label].get()}")
    finally:
        window.destroy()
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if "--selftest" in argv:
        return run_selftest()
    if not acquire_mutex():
        print("A MorningDAW updater window is already open.")
        return 0
    window = UpdaterWindow()
    window.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())