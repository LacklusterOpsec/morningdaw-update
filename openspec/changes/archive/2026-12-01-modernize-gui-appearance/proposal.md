# Proposal

## Why

The window works and tells the truth, but it looks like a Python demo: default Tk
grey, one dense column of label/value pairs, an unstyled monospace box. It is the
first thing anyone sees of this project, and it undersells a tool that is
otherwise careful about what it says.

## What Changes

- A dark, flat theme in place of the default Tk chrome: one palette, one font
  family, consistent spacing.
- The eight facts become cards laid out in a grid, so "installed vs newest" reads
  at a glance instead of being two rows apart.
- A health badge in the header, coloured by verdict, plus a one-line "up to date /
  update available" note.
- Log lines are colour-coded: info muted, success green, warning amber, error red.
- Buttons get an accent style for the primary action and a quiet style for the
  rest, with hover states.
- **No behaviour change.** Same fields, same actions, same read-only contract,
  same thread/queue handoff, same `status_lines()` used by tests.

## Capabilities

### New Capabilities

<!-- none: presentation only -->

### Modified Capabilities

<!-- none: no requirement in `gui-frontend` describes appearance, and none of
     its behaviour changes. skip_specs is set for that reason. -->

## Impact

- `morningdaw_gui.py` only: the `UpdaterWindow` class and a palette constant.
- Tests keep passing because the widget API (`FIELDS`, `_vars`, `_log`, `write`,
  `start_check`, `_finish_check`, `_busy`) is preserved.
- No new dependencies; Tkinter with the `clam` ttk theme.
- The read-only guard test still applies: no state writes, no install calls.