"""Textual front-end for morningdaw-update.

Kept separate from the engine so the scheduler path never imports Textual.
"""

from __future__ import annotations

import logging
import threading

from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Header, Input, RichLog, Static

import morningdaw_update as engine

log = logging.getLogger("morningdaw-update.tui")


class TwoFactorScreen(ModalScreen[str | None]):
    """Ask for a 2FA code without leaving Textual's terminal control."""

    CSS = """
    TwoFactorScreen { align: center middle; }
    #code-box { width: 44; height: auto; padding: 1 2; border: round $accent; background: $surface; }
    #code-input { margin: 1 0; }
    """

    BINDINGS = [("escape", "cancel", "Cancel")]

    def compose(self) -> ComposeResult:
        with Vertical(id="code-box"):
            yield Static("This account needs a two-factor code.")
            yield Input(id="code-input", placeholder="6-digit code")
            yield Button("Confirm", id="code-ok", variant="primary")

    def on_mount(self) -> None:
        self.query_one("#code-input", Input).focus()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "code-ok":
            self.dismiss(self.query_one("#code-input", Input).value)

    def action_cancel(self) -> None:
        self.dismiss(None)


class UpdaterApp(App):
    """A small control panel for the updater."""

    CSS = """
    Screen { layout: vertical; }
    #status { height: auto; padding: 1 2; border: round $accent; }
    #buttons { height: auto; padding: 1 2; }
    #buttons Button { margin-right: 1; }
    #log { height: 1fr; border: round $panel; }
    """

    BINDINGS = [
        ("c", "check", "Check"),
        ("u", "update", "Update"),
        ("r", "rollback", "Rollback"),
        ("q", "quit", "Quit"),
    ]

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)
        with Vertical():
            yield Static("Loading…", id="status")
            with Horizontal(id="buttons"):
                yield Button("Check", id="check", variant="primary")
                yield Button("Update", id="update", variant="success")
                yield Button("Changelog", id="notes")
                yield Button("Rollback", id="rollback", variant="warning")
                yield Button("Quit", id="quit")
            yield RichLog(id="log", wrap=True, highlight=True, markup=True)
        yield Footer()

    def on_mount(self) -> None:
        self.refresh_status()
        self.set_interval(60, self.refresh_status)

    # -- helpers ---------------------------------------------------------

    def refresh_status(self) -> None:
        state = engine.State.load()
        installed = engine.read_installed()
        running = engine.is_running()
        lines = [
            f"[bold]Installed[/bold]  {installed['version'] or 'unknown'}"
            f"   [bold]Latest known[/bold]  {state.latest_version or 'unknown'}",
            f"[bold]Path[/bold]  {installed['location'] or 'unknown'}",
            f"[bold]Account[/bold]  {state.email or 'not signed in'}"
            f"   [bold]Running[/bold]  {'yes' if running else 'no'}",
        ]
        if state.pending_version:
            lines.append(f"[yellow]Pending install: {state.pending_version}[/yellow]")
        if state.last_error:
            lines.append(f"[red]Last error: {state.last_error}[/red]")
        health = engine.assess_health(state)
        colour = "green" if health.ok else "red"
        lines.append(f"[{colour}]Health[/{colour}]  {health.verdict} — {health.reason}")
        lines.append(
            f"[bold]Last success[/bold]  {state.last_success or 'never'}"
            f"   [bold]Failed runs[/bold]  {state.consecutive_failures}"
        )
        self.query_one("#status", Static).update("\n".join(lines))

    def write(self, message: str) -> None:
        self.query_one("#log", RichLog).write(message)

    def ask_code(self, challenge: str) -> str:
        """Runs on the worker thread; the dialog itself runs on the UI thread."""
        answer: dict[str, str | None] = {}
        done = threading.Event()

        def got(value: str | None) -> None:
            answer["code"] = value
            done.set()

        self.call_from_thread(self.push_screen, TwoFactorScreen(), got)
        if not done.wait(120):
            raise engine.UpdaterError("no second-factor code was supplied in time")
        code = (answer.get("code") or "").strip()
        if not code:
            raise engine.UpdaterError("no second-factor code was supplied")
        return code

    # -- actions ---------------------------------------------------------

    def action_check(self) -> None:
        self.run_worker(self._check, thread=True, exclusive=True)

    def _check(self) -> None:
        self.call_from_thread(self.write, "[cyan]Checking the feed…[/cyan]")
        try:
            release = engine.latest_release(engine.fetch_feed(force=True))
            installed = engine.read_installed()
            if engine.version_newer(release.version, installed["version"]):
                self.call_from_thread(
                    self.write,
                    f"[green]Update available:[/green] {installed['version']} → {release.display}",
                )
            else:
                self.call_from_thread(self.write, f"[dim]Up to date ({release.version}).[/dim]")
        except Exception as exc:  # noqa: BLE001 - surfaced to the user
            self.call_from_thread(self.write, f"[red]Check failed:[/red] {exc}")
        self.call_from_thread(self.refresh_status)

    def action_update(self) -> None:
        self.run_worker(self._update, thread=True, exclusive=True)

    def _update(self) -> None:
        self.call_from_thread(self.write, "[cyan]Starting update…[/cyan]")
        try:
            code = engine.run_update(engine.State.load(), twofa=self.ask_code)
        except Exception as exc:  # noqa: BLE001 - surfaced to the user
            self.call_from_thread(self.write, f"[red]Update failed:[/red] {exc}")
            self.call_from_thread(self.refresh_status)
            return
        meaning = {
            engine.EXIT_OK: "already up to date",
            engine.EXIT_UPDATED: "installed",
            engine.EXIT_DEFERRED: "deferred (MorningDAW is running)",
            engine.EXIT_NEEDS_2FA: "needs a 2FA code",
            engine.EXIT_ERROR: "failed",
        }.get(code, f"exit {code}")
        self.call_from_thread(self.write, f"[bold]Result:[/bold] {meaning}")
        self.call_from_thread(self.refresh_status)

    def action_rollback(self) -> None:
        self.run_worker(self._rollback, thread=True, exclusive=True)

    def _rollback(self) -> None:
        if not engine.INSTALLER_DIR.exists():
            self.call_from_thread(self.write, "[red]No kept installers.[/red]")
            return
        zips = sorted(engine.INSTALLER_DIR.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not zips:
            self.call_from_thread(self.write, "[red]No kept installers.[/red]")
            return
        target = zips[0]
        self.call_from_thread(self.write, f"[yellow]Rolling back with {target.name}[/yellow]")
        try:
            state = engine.State.load()
            code = engine.install_zip(target, state, force=True)
            engine.record_outcome(state, code)
            state.save()
            self.call_from_thread(self.write, "[green]Rollback finished.[/green]")
        except Exception as exc:  # noqa: BLE001
            self.call_from_thread(self.write, f"[red]Rollback failed:[/red] {exc}")
        self.call_from_thread(self.refresh_status)

    def on_button_pressed(self, event: Button.Pressed) -> None:
        match event.button.id:
            case "check":
                self.action_check()
            case "update":
                self.action_update()
            case "rollback":
                self.action_rollback()
            case "notes":
                self._show_notes()
            case "quit":
                self.exit()

    def _show_notes(self) -> None:
        try:
            release = engine.latest_release(engine.fetch_feed())
        except Exception as exc:  # noqa: BLE001
            self.write(f"[red]Could not load notes:[/red] {exc}")
            return
        self.write(f"[bold]{release.display}[/bold]")
        for line in release.notes.splitlines():
            self.write(line)


def run_tui() -> int:
    UpdaterApp().run()
    return engine.EXIT_OK


if __name__ == "__main__":
    raise SystemExit(run_tui())
