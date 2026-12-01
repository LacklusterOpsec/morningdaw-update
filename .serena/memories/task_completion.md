# Task completion

- `uv run --script tests/test_offline.py` — all tests pass.
- `uvx ruff check morningdaw_update.py morningdaw_gui.py morningdaw_tui.py tests` — clean.
- If specs or changes were touched: `openspec validate --all --strict`.
- Platform or install changes: exercise the real path (Windows install, or WSL `check` / `run --dry-run`), not only unit tests.
- State in the commit message what was verified live versus only unit-tested.