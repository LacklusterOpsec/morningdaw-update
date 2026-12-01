# Tasks

## 1. Theme and layout

- [x] 1.1 Add the `PALETTE` constant and configure `ttk.Style` with `clam` plus `Accent.TButton` and `Ghost.TButton` (including hover/disabled maps); verify by opening the window and hovering each button
- [x] 1.2 Rebuild the status area as a 3-column card grid driven by the existing `FIELDS`, keeping `_vars` keyed by the same labels; verify `gui --selftest` still prints all eight facts
- [x] 1.3 Add the header: title, health pill coloured by verdict, and an "up to date / x available" note derived from `latest_version` vs installed; verify both states by editing `state.json` behind the window

## 2. Controls and log

- [x] 2.1 Restyle the button row (Check as the accent action, Changelog/Refresh quiet, Close on the right) and disable both network buttons while busy; verify by starting a check and watching the states
- [x] 2.2 Give the log colour tags and a `level` argument on `write()`, keeping the current signature working; verify that a successful check is green, an update notice amber, and a failure red

## 3. Verification

- [x] 3.1 Run the offline suite with the window built by tests (status lines, refresh timer, check paths, single instance) and confirm nothing regressed
- [x] 3.2 Open the window at 100 % and 150 % scaling and confirm the cards do not clip and the badge stays readable
- [x] 3.3 Confirm the read-only guarantee still holds: no new engine calls, and `test_gui_module_cannot_mutate_anything` passes

## Workflow follow-up

- Review on the `gui-theme` branch, then merge to main and archive this change
  (no spec delta to sync).