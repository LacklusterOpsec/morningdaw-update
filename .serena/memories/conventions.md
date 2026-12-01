# Conventions

- One module per concern, no package. New engine behaviour goes in `morningdaw_update.py`; front-ends stay separate modules.
- Dataclasses for state; classes only where dispatch is needed (`Platform`, `UpdaterError` subclasses).
- Errors subclass `UpdaterError`; `main()` maps them to exit 30. User-facing paths never raise bare exceptions.
- Logging through the module-level `log`; `setup_logging` attaches the file handler always and the console unless `--quiet`.
- Type hints on public functions, `from __future__ import annotations` at the top.
- Tests: append functions named `test_*` with plain asserts to `tests/test_offline.py`; they must run offline and without credentials; `main()` discovers and runs them.
- Feature work is an OpenSpec change: proposal → specs → design → tasks → apply → verify → archive. Code edits through Serena; prose (md, specs, docs) through normal edit tools.
- The GUI is read-only by design; `test_gui_module_cannot_mutate_anything` greps its source for `State.save`, `sign_in(`, `download_installer(`, `install_zip(`.