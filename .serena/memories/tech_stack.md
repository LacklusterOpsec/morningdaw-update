# Tech stack

- Python 3.11+ (uv-managed 3.13 in practice). No committed venv; `uv run --script` resolves the PEP 723 header.
- Declared deps: httpx, keyring, rich, textual. Tkinter is stdlib.
- Engine imports stdlib only at module top; httpx/keyring/rich import inside functions. Preserve this so a GUI process never pays for Textual.
- GUI: Tkinter + a Win32 named mutex (ctypes). TUI: Textual.
- Windows-only mechanisms: PowerShell for Event Log, NotifyIcon toast, `Start-Process -Verb RunAs`, schtasks.
- Linux mechanisms: `pgrep`, `tarfile`, systemd user units, `notify-send`.
- Credentials: `keyring` (Credential Manager / Secret Service), service name `morningdaw-update`.
- Lint config in pyproject: ruff, line-length 100, select E,F,I,UP,B.
- CI: GitHub Actions, windows-latest + ubuntu-latest, `MORNINGDAW_SKIP_GUI`-free; GUI tests skip when tkinter is unavailable.