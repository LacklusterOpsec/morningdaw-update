# Design

## Context

`UpdaterWindow` is a single Tk class: status grid, three buttons plus Close, and a
`ScrolledText` log. Tests reach into `FIELDS`, `_vars`, `_log`, `write()`,
`start_check()`, `_finish_check()` and `_busy`, so those names and signatures are
the contract to preserve. Tk widgets accept colours directly; ttk widgets need a
theme that allows colour overrides, which `clam` does on Windows.

## Goals / Non-Goals

**Goals:** look intentional, keep the window readable at 100 % and 150 % scaling,
change nothing about behaviour or the read-only guarantee.

**Non-Goals:** animations, custom title bar, light/dark switching, window
geometry persistence, icons or packaging.

## Decisions

**1. One palette constant, used everywhere.**
A `PALETTE` dict of nine colours (`bg`, `surface`, `surface_alt`, `border`,
`text`, `muted`, `accent`, `ok`, `warn`, `bad`). Plain Tk widgets take `bg`/`fg`
directly; ttk `clam` styles are configured from the same values so buttons match
frames. No colour literals scattered through the code.

**2. Cards, not rows.**
Eight facts in a 3-column grid of bordered `tk.Frame`s: each card is a muted
caption above a larger value. "Installed" and "Newest known" sit side by side,
which is the comparison people actually make.

**3. The badge carries the verdict.**
Header shows `MorningDAW` on the left, a coloured pill on the right
(green `healthy`, red `unhealthy`, grey while loading), and a short note beside
it (`up to date`, `1.9.0 available`). The pill colour is the only saturated thing
on screen, so it reads first.

**4. Log tags instead of prefixes.**
`tk.Text` tags for `info`, `ok`, `warn`, `error`; `write(message, level="info")`
keeps its old signature and defaults to `info`, so existing callers and tests are
unaffected.

**5. Keep the queue handoff.**
`_post`/`_poll_results` and the worker threads stay exactly as they are; this
change only alters what the widgets look like, not how results arrive.

**6. `clam` over the native Windows theme.**
The `vista` theme ignores most colour configuration, which is why the current
window looks unstyled. `clam` is ttk's most configurable built-in and costs
nothing to load.

## Risks / Trade-offs

- **Contrast** — dark palettes fail silently for some users; the chosen text
  (`#e7ecf3`) on `#12151a` is ~14:1, muted (`#8f9bb0`) ~5.5:1, both above AA.
- **Font availability** — Segoe UI and Consolas are stock on Windows; Tk falls
  back cleanly elsewhere, which matters because the GUI can now run on Linux.
- **Fixed palette ignores OS light mode** — accepted; a single deliberate look
  beats a half-applied one.
- **Bigger diff than a restyle looks like** — mitigated by preserving every name
  the tests touch.

## Migration Plan

None. Reverting the commit restores the previous window exactly.