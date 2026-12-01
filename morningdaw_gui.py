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
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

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
        self._action_buttons: list[ttk.Button] = []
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
        controls.pack(fill="x", pady=(0, 8))
        for text, command, style_name in (
            ("Update now", self.start_update, "Accent.TButton"),
            ("Sign in", self.start_sign_in, "Ghost.TButton"),
            ("Rollback", self.start_rollback, "Ghost.TButton"),
            ("Install file…", self.start_install_file, "Ghost.TButton"),
            ("Changelog", self.start_notes, "Ghost.TButton"),
            ("Refresh", self.refresh, "Ghost.TButton"),
        ):
            button = ttk.Button(controls, text=text, style=style_name, command=command)
            button.pack(side="left", padx=(0, 8))
            self._action_buttons.append(button)
        self._close = ttk.Button(controls, text="Close", style="Ghost.TButton", command=self.destroy)
        self._close.pack(side="right")
        self._activity = tk.Label(controls, text="", bg=p["bg"], fg=p["muted"], font=("Segoe UI", 9))
        self._activity.pack(side="right", padx=(0, 12))

        self._progress = ttk.Progressbar(outer, mode="determinate", style="Horizontal.TProgressbar")
        style.configure(
            "Horizontal.TProgressbar",
            background=p["accent"],
            troughcolor=p["surface"],
            bordercolor=p["bg"],
            lightcolor=p["accent"],
            darkcolor=p["accent"],
        )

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
        scroll = ttk.Scrollbar(log_frame, style="Slim.Vertical.TScrollbar", command=self._log.yview)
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
            text=health.verdict.upper(), bg=p["ok"] if health.ok else p["bad"], fg="#08111c"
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
        for button in self._action_buttons:
            button.configure(state=state)
        if not busy:
            self._activity.configure(text="")
            self._hide_progress()

    # -- progress -------------------------------------------------------

    def _show_progress(self, received: int, total: int | None) -> None:
        if not self._progress.winfo_ismapped():
            self._progress.pack(fill="x", pady=(0, 10), before=self._log.master)
        if total:
            self._progress.stop()
            self._progress.configure(mode="determinate", maximum=total, value=received)
            self._activity.configure(
                text=f"downloading {received / 1_048_576:.1f} / {total / 1_048_576:.1f} MB"
            )
        else:
            self._progress.configure(mode="indeterminate")
            self._progress.start(12)
            self._activity.configure(text="downloading…")

    def _hide_progress(self) -> None:
        self._progress.stop()
        if self._progress.winfo_ismapped():
            self._progress.pack_forget()

    def _progress_callback(self, received: int, total: int | None) -> None:
        self._post(lambda r=received, t=total: self._show_progress(r, t))

    def _ask_code(self, challenge: str) -> str:
        """Runs on the worker thread; the dialog itself runs on the UI thread."""
        answer: dict[str, str | None] = {}
        done = threading.Event()

        def ask() -> None:
            try:
                answer["code"] = simpledialog.askstring(
                    "Two-factor code",
                    "This account needs a two-factor code.\nEnter the current code:",
                    parent=self,
                )
            finally:
                done.set()

        self._post(ask)
        if not done.wait(120):
            raise engine.UpdaterError("no second-factor code was supplied in time")
        code = (answer.get("code") or "").strip()
        if not code:
            raise engine.UpdaterError("no second-factor code was supplied")
        return code

    # -- check and notes ------------------------------------------------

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
            self._log.see(start)
        self._set_busy(False)

    # -- update ---------------------------------------------------------

    def start_update(self) -> None:
        if self._busy:
            return
        self._set_busy(True)
        self.write("Starting update…", "info")
        threading.Thread(target=self._update_worker, daemon=True).start()

    def _update_worker(self) -> None:
        try:
            code = engine.run_update(
                engine.State.load(), twofa=self._ask_code, progress=self._progress_callback
            )
            self._post(lambda finished=code: self._finish_update(finished, None))
        except Exception as exc:  # noqa: BLE001
            self._post(lambda error=exc: self._finish_update(None, error))

    def _finish_update(self, code: int | None, error: Exception | None) -> None:
        if error is not None:
            self.write(f"Update failed: {error}", "error")
        else:
            text = _code_text(code)
            self.write(f"Update finished: {text}", "ok" if code in (0, 10) else "warn")
        self._set_busy(False)
        self.refresh()

    # -- sign in --------------------------------------------------------

    def start_sign_in(self) -> None:
        if self._busy:
            return
        dialog = SignInDialog(self)
        self.wait_window(dialog)
        if not dialog.result:
            return
        email, password, code = dialog.result
        self._set_busy(True)
        self.write("Signing in…", "info")
        threading.Thread(
            target=self._sign_in_worker, args=(email, password, code), daemon=True
        ).start()

    def _sign_in_worker(self, email: str, password: str, code: str) -> None:
        try:
            session = engine.login_and_store(email, password, code or None)
            self._post(lambda s=session: self._finish_sign_in(s, None))
        except Exception as exc:  # noqa: BLE001
            self._post(lambda error=exc: self._finish_sign_in(None, error))

    def _finish_sign_in(self, session, error: Exception | None) -> None:
        if error is not None:
            self.write(f"Sign-in failed: {error}", "error")
        else:
            self.write(f"Signed in as {session.email or 'unknown'} (user {session.user_id}).", "ok")
        self._set_busy(False)
        self.refresh()

    # -- rollback and install -------------------------------------------

    def start_rollback(self) -> None:
        if self._busy:
            return
        folder = engine.INSTALLER_DIR
        zips = (
            sorted(folder.glob("*.zip"), key=lambda path: path.stat().st_mtime, reverse=True)
            if folder.exists()
            else []
        )
        if not zips:
            self.write("No kept installers to roll back to.", "warn")
            return
        dialog = ChoiceDialog(self, "Roll back to which build?", [z.name for z in zips])
        self.wait_window(dialog)
        if dialog.result is None:
            return
        target = zips[dialog.result]
        if not messagebox.askyesno(
            "Roll back",
            f"Reinstall {target.name}?\n\nThis replaces the installed MorningDAW.",
            parent=self,
        ):
            return
        self._set_busy(True)
        self.write(f"Rolling back with {target.name}…", "warn")
        threading.Thread(target=self._install_worker, args=(target,), daemon=True).start()

    def start_install_file(self) -> None:
        if self._busy:
            return
        chosen = filedialog.askopenfilename(
            parent=self,
            title="Choose an installer zip",
            filetypes=[("Installer zip", "*.zip"), ("All files", "*.*")],
        )
        if not chosen:
            return
        target = Path(chosen)
        if not messagebox.askyesno(
            "Install file",
            f"Install {target.name}?\n\nThis replaces the installed MorningDAW.",
            parent=self,
        ):
            return
        self._set_busy(True)
        self.write(f"Installing {target.name}…", "warn")
        threading.Thread(target=self._install_worker, args=(target,), daemon=True).start()

    def _install_worker(self, target: Path) -> None:
        try:
            verify = engine.verify_zip(target)
            if verify.get("checksum_ok") is False:
                raise engine.UpdaterError("checksum mismatch; refusing to install")
            code = engine.install_zip(target, engine.State.load(), force=True)
            self._post(lambda finished=code: self._finish_install(finished, None))
        except Exception as exc:  # noqa: BLE001
            self._post(lambda error=exc: self._finish_install(None, error))

    def _finish_install(self, code: int | None, error: Exception | None) -> None:
        if error is not None:
            self.write(f"Install failed: {error}", "error")
        else:
            self.write(f"Install finished: {_code_text(code)}", "ok" if code in (0, 10) else "warn")
        self._set_busy(False)
        self.refresh()

def _code_text(code: int | None) -> str:
    return {
        engine.EXIT_OK: "already up to date",
        engine.EXIT_UPDATED: "installed",
        engine.EXIT_DEFERRED: "deferred (MorningDAW is running)",
        engine.EXIT_NEEDS_2FA: "needs a two-factor code",
        engine.EXIT_ERROR: "failed",
    }.get(code, f"exit {code}")


class SignInDialog(tk.Toplevel):
    """Modal email/password/code form. Sets `result` to a 3-tuple, or leaves it None."""

    def __init__(self, parent):
        super().__init__(parent)
        p = parent.PALETTE
        self.result: tuple[str, str, str] | None = None
        self.title("Sign in")
        self.configure(bg=p["bg"])
        self.resizable(False, False)
        self.transient(parent)
        body = tk.Frame(self, bg=p["bg"], padx=18, pady=16)
        body.pack(fill="both", expand=True)
        self._email = tk.StringVar(value=engine.stored_email() or "")
        self._password = tk.StringVar()
        self._code = tk.StringVar()
        rows = (
            ("Email", self._email, False),
            ("Password", self._password, True),
            ("2FA code (if enabled)", self._code, False),
        )
        for row, (label, var, secret) in enumerate(rows):
            tk.Label(body, text=label, bg=p["bg"], fg=p["muted"], font=("Segoe UI", 9)).grid(
                row=row, column=0, sticky="w", pady=6
            )
            entry = tk.Entry(
                body, textvariable=var, width=34, relief="flat", bg=p["surface"], fg=p["text"],
                insertbackground=p["text"], show="*" if secret else "",
            )
            entry.grid(row=row, column=1, sticky="we", padx=(12, 0), pady=6)
            if row == 0:
                entry.focus_set()
        buttons = tk.Frame(body, bg=p["bg"])
        buttons.grid(row=len(rows), column=0, columnspan=2, sticky="e", pady=(10, 0))
        ttk.Button(buttons, text="Sign in", style="Accent.TButton", command=self._submit).pack(
            side="right"
        )
        ttk.Button(buttons, text="Cancel", style="Ghost.TButton", command=self.destroy).pack(
            side="right", padx=(0, 8)
        )
        self.bind("<Return>", lambda event: self._submit())
        self.bind("<Escape>", lambda event: self.destroy())
        self.grab_set()

    def _submit(self) -> None:
        email = self._email.get().strip()
        password = self._password.get()
        if not email or not password:
            messagebox.showwarning("Sign in", "Email and password are both required.", parent=self)
            return
        self.result = (email, password, self._code.get().strip())
        self.destroy()


class ChoiceDialog(tk.Toplevel):
    """Modal single-choice list. Sets `result` to the chosen index, or leaves it None."""

    def __init__(self, parent, title: str, options: list[str]):
        super().__init__(parent)
        p = parent.PALETTE
        self.result: int | None = None
        self.title(title)
        self.configure(bg=p["bg"])
        self.transient(parent)
        body = tk.Frame(self, bg=p["bg"], padx=16, pady=14)
        body.pack(fill="both", expand=True)
        frame = tk.Frame(body, bg=p["border"], padx=1, pady=1)
        frame.pack(fill="both", expand=True)
        self._list = tk.Listbox(
            frame, height=min(10, len(options)), bg=p["surface"], fg=p["text"],
            selectbackground=p["accent"], selectforeground="#08111c", relief="flat",
            highlightthickness=0, activestyle="none", font=("Consolas", 9),
        )
        for option in options:
            self._list.insert("end", option)
        self._list.selection_set(0)
        self._list.pack(fill="both", expand=True)
        buttons = tk.Frame(body, bg=p["bg"])
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(buttons, text="Install", style="Accent.TButton", command=self._submit).pack(
            side="right"
        )
        ttk.Button(buttons, text="Cancel", style="Ghost.TButton", command=self.destroy).pack(
            side="right", padx=(0, 8)
        )
        self._list.bind("<Double-Button-1>", lambda event: self._submit())
        self.bind("<Return>", lambda event: self._submit())
        self.bind("<Escape>", lambda event: self.destroy())
        self.grab_set()

    def _submit(self) -> None:
        selection = self._list.curselection()
        if not selection:
            return
        self.result = int(selection[0])
        self.destroy()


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