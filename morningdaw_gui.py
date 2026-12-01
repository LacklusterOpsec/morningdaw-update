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
from datetime import datetime
from tkinter import ttk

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
        ("Last success", _human_time(state.last_success)),
        ("Failed runs", str(state.consecutive_failures)),
    ]

def _human_time(value: str | None) -> str:
    """ISO timestamp -> '2026-11-30 19:42' in local time, or pass it through."""
    if not value:
        return "never"
    try:
        return datetime.fromisoformat(value).astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return value

def _plain_text(line: str) -> str:
    """Flatten the markdown the release feed uses into something a log can show."""
    text = line.replace("**", "").replace("__", "").rstrip()
    stripped = text.lstrip()
    if stripped.startswith("* "):
        return "• " + stripped[2:]
    return text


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
    PALETTE = {
        "bg": "#12151a",
        "surface": "#1a1f27",
        "surface_alt": "#232a35",
        "border": "#2d3644",
        "text": "#e7ecf3",
        "muted": "#8f9bb0",
        "accent": "#5aa9ff",
        "accent_hover": "#7dbcff",
        "ok": "#5fd38d",
        "warn": "#ffbf69",
        "bad": "#ff6b6b",
    }

    def __init__(self) -> None:
        super().__init__()
        self.title("MorningDAW updater")
        self.geometry("820x800")
        self.minsize(700, 560)
        self.configure(bg=self.PALETTE["bg"])
        self._busy = False
        self._vars: dict[str, tk.StringVar] = {}
        self._results: queue.Queue = queue.Queue()
        _scale_for_dpi(self)
        self._build()
        self.refresh()
        self.write("Ready — Check for updates to look for a newer build.", "info")
        self.after(REFRESH_MS, self._tick)
        self.after(100, self._poll_results)

    # -- layout ---------------------------------------------------------

    def _build(self) -> None:
        p = self.PALETTE
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Accent.TButton",
            background=p["accent"],
            foreground="#08111c",
            borderwidth=0,
            focusthickness=0,
            padding=(16, 8),
            font=("Segoe UI", 10, "bold"),
        )
        style.map(
            "Accent.TButton",
            background=[("active", p["accent_hover"]), ("disabled", p["surface_alt"])],
            foreground=[("disabled", p["muted"])],
        )
        style.configure(
            "Ghost.TButton",
            background=p["surface"],
            foreground=p["text"],
            borderwidth=0,
            focusthickness=0,
            padding=(14, 8),
            font=("Segoe UI", 10),
        )
        style.map(
            "Ghost.TButton",
            background=[("active", p["surface_alt"]), ("disabled", p["surface"])],
            foreground=[("disabled", p["muted"])],
        )

        outer = tk.Frame(self, bg=p["bg"], padx=18, pady=16)
        outer.pack(fill="both", expand=True)

        header = tk.Frame(outer, bg=p["bg"])
        header.pack(fill="x")
        tk.Label(
            header, text="MorningDAW", bg=p["bg"], fg=p["text"], font=("Segoe UI", 19, "bold")
        ).pack(side="left")
        self._badge = tk.Label(
            header, text="…", bg=p["surface_alt"], fg=p["muted"], font=("Segoe UI", 8, "bold"),
            padx=10, pady=3,
        )
        self._badge.pack(side="right")
        self._note = tk.Label(header, text="", bg=p["bg"], fg=p["muted"], font=("Segoe UI", 10))
        self._note.pack(side="right", padx=(0, 12))

        cards = tk.Frame(outer, bg=p["bg"])
        cards.pack(fill="x", pady=(16, 14))
        positions = {
            "Installed": (0, 0),
            "Newest known": (0, 1),
            "Pending install": (0, 2),
            "MorningDAW": (1, 0),
            "Account": (1, 1),
            "Health": (1, 2),
            "Last success": (2, 0),
            "Failed runs": (2, 1),
        }
        for column in range(3):
            cards.columnconfigure(column, weight=1, uniform="card")
        for row in range(3):
            cards.rowconfigure(row, weight=1, uniform="card")

        for label in FIELDS:
            row, column = positions[label]
            card = tk.Frame(
                cards, bg=p["surface"], highlightbackground=p["border"], highlightthickness=1,
                padx=12, pady=9,
            )
            card.grid(
                row=row, column=column, sticky="nsew",
                padx=(0 if column == 0 else 9, 0), pady=(0 if row == 0 else 9, 0),
            )
            tk.Label(
                card, text=label.upper(), bg=p["surface"], fg=p["muted"], font=("Segoe UI", 7, "bold")
            ).pack(anchor="w")
            var = tk.StringVar(value="…")
            tk.Label(
                card, textvariable=var, bg=p["surface"], fg=p["text"], font=("Segoe UI", 11),
                anchor="w", justify="left", wraplength=210,
            ).pack(anchor="w", fill="x", pady=(3, 0))
            self._vars[label] = var

        controls = tk.Frame(outer, bg=p["bg"])
        controls.pack(fill="x", pady=(0, 10))
        self._check = ttk.Button(
            controls, text="Check for updates", style="Accent.TButton", command=self.start_check
        )
        self._check.pack(side="left")
        self._notes = ttk.Button(
            controls, text="Changelog", style="Ghost.TButton", command=self.start_notes
        )
        self._notes.pack(side="left", padx=(8, 0))
        ttk.Button(controls, text="Refresh", style="Ghost.TButton", command=self.refresh).pack(
            side="left", padx=(8, 0)
        )
        ttk.Button(controls, text="Close", style="Ghost.TButton", command=self.destroy).pack(
            side="right"
        )
        self._activity = tk.Label(controls, text="", bg=p["bg"], fg=p["muted"], font=("Segoe UI", 9))
        self._activity.pack(side="right", padx=(0, 12))

        log_frame = tk.Frame(outer, bg=p["border"], padx=1, pady=1)
        log_frame.pack(fill="both", expand=True)
        self._log = tk.Text(
            log_frame, bg="#0d1117", fg=p["text"], insertbackground=p["text"], relief="flat",
            padx=10, pady=8, wrap="word", height=16, font=("Consolas", 9), borderwidth=0,
            highlightthickness=0, state="disabled",
        )
        style.layout(
            "Slim.Vertical.TScrollbar",
            [
                (
                    "Vertical.Scrollbar.trough",
                    {
                        "children": [("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})],
                        "sticky": "ns",
                    },
                )
            ],
        )
        style.configure(
            "Slim.Vertical.TScrollbar",
            background=p["surface_alt"],
            troughcolor=p["bg"],
            bordercolor=p["bg"],
            lightcolor=p["bg"],
            darkcolor=p["bg"],
            arrowcolor=p["muted"],
            gripcount=0,
            width=10,
        )
        style.map("Slim.Vertical.TScrollbar", background=[("active", p["accent"])])
        scroll = ttk.Scrollbar(
            log_frame, style="Slim.Vertical.TScrollbar", command=self._log.yview
        )
        self._log.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self._log.pack(side="left", fill="both", expand=True)
        self._log.tag_configure("info", foreground="#b9c4d4")
        self._log.tag_configure("ok", foreground=p["ok"])
        self._log.tag_configure("warn", foreground=p["warn"])
        self._log.tag_configure("error", foreground=p["bad"])
        self._log.tag_configure("title", foreground=p["text"], font=("Consolas", 9, "bold"))

        style.configure(
            "Vertical.TScrollbar",
            background=p["surface_alt"],
            troughcolor=p["bg"],
            bordercolor=p["bg"],
            arrowcolor=p["muted"],
            width=12,
        )

    # -- state ----------------------------------------------------------

    def refresh(self) -> None:
        state = engine.State.load()
        installed = engine.read_installed()
        running = engine.is_running()
        health = engine.assess_health(state)
        for label, value in status_lines(state, installed, running, health):
            self._vars[label].set(value)

        p = self.PALETTE
        self._badge.configure(
            text=health.verdict.upper(),
            bg=p["ok"] if health.ok else p["bad"],
            fg="#08111c",
        )
        current = str(installed.get("version") or "")
        latest = state.latest_version or ""
        if latest and current and engine.version_newer(latest, current):
            self._note.configure(text=f"{latest} available", fg=p["warn"])
        elif latest:
            self._note.configure(text="up to date", fg=p["muted"])
        else:
            self._note.configure(text="no feed yet", fg=p["muted"])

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

    def write(self, message: str, level: str = "info") -> None:
        self._log.configure(state="normal")
        self._log.insert("end", message.rstrip() + "\n", level)
        self._log.see("end")
        self._log.configure(state="disabled")

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        state = "disabled" if busy else "normal"
        self._check.configure(state=state)
        self._notes.configure(state=state)
        self._activity.configure(text="working…" if busy else "")

    # -- actions --------------------------------------------------------

    def start_check(self) -> None:
        if self._busy:
            return
        self._set_busy(True)
        self.write("Checking the feed…", "info")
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
            self.write(f"Check failed: {error}", "error")
        else:
            text = message or "Check finished."
            self.write(text, "warn" if text.startswith("Update available") else "ok")
        self._set_busy(False)
        self.refresh()

    def start_notes(self) -> None:
        if self._busy:
            return
        self._set_busy(True)
        self.write("Loading release notes…", "info")
        threading.Thread(target=self._notes_worker, daemon=True).start()

    def _notes_worker(self) -> None:
        try:
            release = engine.latest_release(engine.fetch_feed())
            self._post(lambda rel=release: self._finish_notes(rel, None))
        except Exception as exc:  # noqa: BLE001
            self._post(lambda error=exc: self._finish_notes(None, error))

    def _finish_notes(self, release, error: Exception | None) -> None:
        if error is not None:
            self.write(f"Could not load release notes: {error}", "error")
        else:
            start = self._log.index("end-1c")
            self.write(f"— {release.display} —", "title")
            for line in (release.notes or "(no notes published)").splitlines():
                self.write(_plain_text(line), "info")
            # write() scrolls to the end; notes should open at their first line
            self._log.see(start)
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