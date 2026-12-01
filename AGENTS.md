# Agent notes

## OpenSpec + Serena

`openspec/specs/**` is prose and the source of truth for behaviour.
`.serena/memories/**` holds operating knowledge only — commands, environment
quirks, architecture map. Never restate a spec as a memory; both are committed.

- Change code via Serena's symbol tools. Change proposal/task/spec prose with
  normal file edits, then `openspec validate <change>`.
- Never run Serena's `replace_in_files` over `openspec/**` — it breaks the
  requirement formatting validate depends on.
- Tasks in `tasks.md` name symbols: resolve with `find_symbol` first, and check
  `find_referencing_symbols` before changing a signature.
- `get_diagnostics_for_file` is the only type feedback available (no LSP in V2).
