# Design

## Context

The engine's interactive paths assume a terminal:

- `sign_in` calls `_prompt_2fa()`, which is `rich.prompt.Prompt` on stdin.
- `cmd_run(args)` reads `args.interactive`, `args.force`, `args.no_notify`.
- `download_installer` streams to disk with no progress signal.

The GUI already has the thread/queue discipline needed for long work
(`_post`/`_poll_results`), and `install_zip` already handles elevation and state
writing itself.

## Goals / Non-Goals

**Goals:** every action is a thin call into the engine; a 2FA challenge is
answerable without a terminal; a 30 MB download shows progress; a failure is
reported in the same words the CLI uses.

**Non-Goals:** cancel/abort of a running install, task registration (elevation +
scheduler story), background/tray operation, and any queueing of multiple
actions.

## Decisions

**1. A provider, not a mode.**
`sign_in(state, interactive=True, twofa=None)`. When `twofa` is supplied it is
called with the challenge and its return value used as the code; `interactive`
keeps the CLI's stdin prompt; neither means `Needs2FA` propagates, as today. This
is the smallest change that lets a caller answer the challenge without teaching
the engine about dialogs.

**2. `run_update()` becomes the engine entry point; `cmd_run` becomes a wrapper.**
`run_update(state, *, force, dry_run, interactive, no_notify, twofa, progress)`
holds the health bookkeeping and exception mapping that `cmd_run` had. The CLI
passes its flags; the window passes providers and `dry_run=False`. One code path,
so the window cannot drift from the CLI's behaviour or exit codes.

**3. Progress is a callback with bytes, not a percentage.**
`download_installer(..., progress=callable(received, total))`, called per 256 KiB
chunk; `total` is `content-length` or `None` when the server omits it. The window
turns that into a determinate bar when `total` is known and an indeterminate one
when it is not. Bytes keep the engine free of UI concepts.

**4. The worker blocks on a `threading.Event` while the dialog is up.**
Tk widgets cannot be touched off-thread, and a modal dialog must run on the UI
thread. So the worker posts a "ask for a code" callable, waits on an event with a
120 s timeout, and the UI thread runs `simpledialog`. Timeout or an empty answer
raises `UpdaterError`, which `run_update` already maps to exit `30` and a health
failure — no special case.

**5. One busy state for every action.**
All action buttons disable together while anything runs, and a progress bar
appears under the action row. Two concurrent installs are impossible by
construction rather than by locking.

**6. Rollback and install-file confirm before acting.**
`messagebox.askyesno` with the filename and version, because both replace the
installed application. Nothing about it is reversible from the window.

## Risks / Trade-offs

- **UAC appears while the window is busy** — the prompt is raised by the installer
  process, not by us; dismissing it surfaces as "elevation was refused" and the
  run fails honestly.
- **A closed sign-in dialog aborts the run** — intended; the alternative (cached
  password reuse after a refusal) is worse.
- **Progress floods the queue** on a fast connection (~140 posts for 35 MB) —
  harmless; `_poll_results` drains everything available each tick.
- **The GUI now imports install functions**, so the old "read-only" grep test is
  replaced by "no state writes and no private I/O" rather than deleted outright.

## Migration Plan

None. Reverting the change restores the read-only window; specs go back with it.